"""Rhythmic hypotheses and stem checks for short 4/4 references."""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Phrase:
    bpm: int
    start: float
    bars: int
    style: str
    pulse: int


def alignment(hits, bpm):
    """Fit a bar phase to repeated accents, not just the first kick in the file."""
    beat = 60/bpm
    kick = np.array([t/beat for k, t, _, v in hits if k == 36 and v >= 70])
    snare = np.array([t/beat for k, t, _, v in hits if k == 38 and v >= 74])
    if not len(kick) and not len(snare):
        return 0., 0., False
    # One hundred possible positions per beat. Circular distance lets a
    # recording start partway through the first measure.
    phase = np.arange(400)/100

    def fit(events, offset, period):
        if not len(events):
            return np.zeros_like(phase)
        delta = (events[:, None]-phase-offset+period/2) % period - period/2
        return np.exp(-.5*(delta/.10)**2).mean(axis=0)

    down = fit(kick, 0, 4)
    back = fit(snare, 1, 2)
    sync = fit(kick, 2.5, 4)
    scores = down + .55*fit(kick, 0, 2) + back + .55*sync
    # Resolve equivalent beats (e.g. a repeating two-beat pattern) in favor
    # of the earliest full bar, including a pickup just before sample zero.
    peaks = (scores >= np.roll(scores, 1)) & (scores > np.roll(scores, -1))
    options = np.flatnonzero(peaks & (scores >= scores.max()-.07))
    i = min(options, key=lambda j: 0 if phase[j] > 3.94 else phase[j])
    start = float(phase[i]*beat)
    if min(start, 4*beat-start) < .035:
        start = 0.
    two_step = (155 <= bpm <= 190 and len(snare) >= 4 and len(kick) >= 4
                and back[i] > .58 and down[i] > .28 and sync[i] > .18)
    return start, float(scores[i]), bool(two_step)


def phrase(hits, pulse_bpm, duration, override=None):
    """Prefer a supported two-step break; otherwise retain ambiguous pulses."""
    bpm = override or pulse_bpm
    start, score, two_step = alignment(hits, bpm)
    if not override:
        for alternate in (pulse_bpm*2, round(pulse_bpm/2)):
            if 65 <= alternate <= 190:
                offset, fit, fast_break = alignment(hits, alternate)
                if fast_break or (not two_step and fit > score+.48 and fit > 1.55):
                    bpm, start, score, two_step = alternate, offset, fit, fast_break
    full = int(((duration-start)*bpm/60+.1)/4)
    if full < 1:
        raise ValueError("Capture a longer passage with at least one complete bar.")
    bars = max(b for b in (1, 2, 4, 8) if b <= full)
    return Phrase(bpm, start, bars, "two-step DnB" if two_step else "4/4", pulse_bpm)


def bass_register(stereo, notes):
    """Correct individual octave errors only with strong fundamental evidence."""
    signal = stereo.mean(axis=0)
    result = []
    for pitch, start, length, velocity in notes:
        middle = round((start+length/2)*44100)
        radius = min(5292, round(length*22050))
        x = signal[max(0, middle-radius):middle+radius]
        if len(x) >= 4410:
            power = abs(np.fft.rfft(x*np.hanning(len(x)), 44100))**2
            dominant = 25 + int(power[25:181].argmax())
            measured = 69 + 12*np.log2(dominant/440)
            expected = round(440*2**((pitch-69)/12))
            if (abs(abs(measured-pitch)-12) < .8 and
                    power[dominant] > 12*power[max(0, expected-3):expected+4].max()):
                pitch += 12 if measured > pitch else -12
        result.append([pitch, start, length, velocity])
    return result


def sung_notes(notes):
    """Conservative melody gate. Short scattered pitch fragments often come from speech."""
    sustained = [n for n in notes if n[2] >= .18 and n[3] >= 60]
    if len(sustained) < 2 or sum(n[2] for n in sustained) < .8:
        return []
    return [n for n in notes if n[2] >= .1 and n[3] >= 55]


def _tone_path(stereo, role):
    """Trace one dominant pitched component only on clearly tonal stems."""
    signal = stereo.mean(axis=0)
    if signal.std() < .25*stereo.std():
        signal = stereo[0]
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(signal, 2205), 4410)[::441]
    freqs = np.fft.rfftfreq(16384, 1/44100)
    lo, hi = (27, 280) if role == "bass" else (78, 2100)
    first, last = np.searchsorted(freqs, [lo, hi])
    window = np.hanning(4410).astype(np.float32)
    pitch, amplitude = [], []
    focused = total = 0.
    for start in range(0, len(frames), 64):
        power = np.abs(np.fft.rfft(frames[start:start+64]*window, 16384))**2
        peak = power[:, first:last].argmax(axis=1)+first
        rows = np.arange(len(peak))
        a, b, c = np.log(np.maximum(1e-15, power[rows[:, None], peak[:, None]+[-1, 0, 1]])).T
        delta = np.clip(.5*(a-c)/np.minimum(a-2*b+c, -1e-8), -.5, .5)
        pitch.extend(69 + 12*np.log2((peak+delta)*freqs[1]/440))
        amplitude.extend(np.sqrt(power[rows, peak]))
        focused += float(power[rows[:, None], peak[:, None]+np.arange(-6, 7)].sum())
        total += float(power.sum())
    if not total or focused/total < .8:
        return None
    amp = np.asarray(amplitude)
    # A median filter suppresses brief bends and octave blips at transitions.
    path = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(pitch, 3, mode="edge"), 7), axis=1)
    level = 20*np.log10(np.maximum(amp/amp.max(), 1e-7))
    path[level < -24] = np.nan
    return path, level


def _held_notes(path, levels):
    """Split on sustained pitch changes, silence or a clear new attack."""
    notes = []
    start = key = None
    for i in range(len(path)+1):
        audible = i < len(path) and np.isfinite(path[i])
        if start is not None:
            # Require persistence through slides or brief pitch-detector wobble.
            change = (audible and abs(path[i]-key) > .68
                      and np.count_nonzero(abs(path[i:i+6]-key) > .68) >= 5)
            attack = (audible and i-start >= 9 and i+5 < len(path)
                      and levels[i] == min(levels[i-4:i+5])
                      and min(max(levels[max(start,i-10):i]), max(levels[i+1:i+11]))-levels[i] > 12)
            if not (change or attack or not audible):
                continue
            if i-start >= 7 and (i-start >= 14 or max(levels[start:i]) > -13):
                # The centered analysis window anticipates soft attacks. Move
                # to the rising edge, with a 40 ms limit for slow swells.
                edge = start
                threshold = max(levels[start:min(i, start+8)])-8
                while edge < min(i-1, start+4) and levels[edge] < threshold:
                    edge += 1
                velocity = int(np.clip(83+max(levels[start:i])*1.6, 46, 86))
                notes.append([key, edge/100, (i-edge)/100, velocity])
            start = None
        if audible and start is None:
            lookahead = path[i:i+7]
            valid = lookahead[np.isfinite(lookahead)]
            if len(valid) >= 5:
                key = round(float(np.median(valid)))
                start = i
    return notes


def refine_tones(stereo, role, raw, origin, bpm, beats):
    """Return note times in seconds. Preserve polyphony when a single tone is uncertain."""
    path = _tone_path(stereo, role)
    if path is not None:
        traced = _held_notes(*path)
        if traced:
            raw = traced
    elif role == "bass":
        raw = bass_register(stereo, raw)
    end = origin+beats*60/bpm
    result = []
    for k, t, d, v in raw:
        stop = min(t+d, end)
        t = max(t, origin)
        if stop-t < .055:
            continue
        # Anchor near-grid attacks without moving more distant syncopations.
        beat = (t-origin)*bpm/60
        nearest = round(beat*4)/4
        if abs(nearest-beat) < .095:
            t = origin+nearest*60/bpm
        if stop-t >= .04:
            result.append([k, t, stop-t, v])
    return result


def smooth_grid(notes, bpm, beats, mono):
    """Join fragments by voice. Leave a gap or a repeated staccato note intact."""
    result, previous = [], {}
    for note in notes:
        pitch, t, d, velocity = note
        voice = None if mono else pitch
        last = previous.get(voice)
        if last and last[0] == pitch:
            gap = t-(last[1]+last[2])
            if (gap <= .025*bpm/60 and min(d, last[2]) < .13*bpm/60
                    and velocity <= last[3]+5):
                last[2] = min(beats-last[1], t+d-last[1])
                continue
        if d < .055*bpm/60:
            continue
        previous[voice] = note.copy()
        result.append(previous[voice])
    return result
