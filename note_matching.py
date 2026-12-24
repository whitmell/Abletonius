"""Per-event reference measurements and bounded edits relative to the original MIDI."""
import numpy as np


def dominant(signal, rate):
    """Interpolate a single clear peak. Avoid inferring one pitch from a chord."""
    if len(signal) < rate*.095 or signal.std() < 1e-5:
        return None
    signal = signal[:round(.4*rate)]
    n = 2**int(np.ceil(np.log2(len(signal)*4)))
    power = abs(np.fft.rfft(signal*np.hanning(len(signal)), n))**2
    i = int(power.argmax())
    radius = int(np.ceil(2*n/len(signal)))
    if not 26 <= i*rate/n <= 2100 or power[max(0,i-radius):i+radius+1].sum() < .72*power.sum():
        return None
    a, b, c = np.log(np.maximum(1e-18, power[i-1:i+2]))
    freq = (i+.5*(a-c)/min(a-2*b+c, -1e-12))*rate/n
    midi = float(69+12*np.log2(freq/440))
    return round(midi) if abs(midi-round(midi)) < .35 else None


def targets(region, notes, bpm, role, hits=(), origin=0):
    """Measure before discarding the separated stem. Times are loop-relative beats."""
    x = region.mean(axis=0)
    if x.std() < .25*region.std():
        x = region[0]
    scale = 44100*60/bpm
    result = []
    for k, t, d, v in sorted(notes, key=lambda n: (n[1], n[0])):
        when, pitch = t, None
        if role == "Drums":
            nearby = [(s-origin)*bpm/60 for pad, s, *_ in hits
                      if pad == k and abs((s-origin)*bpm/60-t) < .06]
            if nearby:
                when = min(nearby, key=lambda a: abs(a-t))
        else:
            chord = any(j != k and u < t+.8*d and u+l > t+.2*d for j, u, l, _ in notes)
            if not chord:
                a, b = round(t*scale), round((t+d)*scale)
                segment = x[a:b]
                center = max(0, (len(segment)-17640)//2)
                pitch = dominant(segment[center:center+17640], 44100)
                if pitch is not None and abs(pitch-k) not in (0, 1, 2, 12):
                    pitch = None
                # Refine a clear rising edge only if preceded by a quiet interval.
                hop = 220
                begin = max(0, a-min(round(.12*scale), 3520))
                edge = x[begin:min(b, a+3520)]
                energy = np.mean(edge[:len(edge)//hop*hop].reshape(-1, hop)**2, axis=1)
                if len(energy) >= 6 and energy.max() > 1e-9:
                    crossings = np.flatnonzero(energy > .16*energy.max())
                    if len(crossings) and crossings[0] >= 3:
                        when = (begin+int(crossings[0])*hop)/scale
        result.append([pitch, round(max(0., when), 6), k, t, d])
    return result


def edits(evidence, original, octave=0, drums=False):
    """Match by stable original note order. Shorten a release to protect the next onset."""
    if len(evidence) != len(original):
        return {}
    adjusted = []
    for (measured, when, key, t, _), (_, start, pitch, length, index) in zip(evidence, original):
        shift = 0
        if not drums and measured is not None:
            delta = measured+octave-pitch
            if abs(delta) in (1, 2, 12):
                shift = delta
        offset = round(when-start, 5)
        if abs(offset) > .15 or abs(offset) < .009 or start+offset < 0:
            offset = 0
        adjusted.append((index, pitch+shift, start, length, shift, offset))
    result = {}
    next_start = {}
    for i, pitch, start, length, shift, offset in reversed(adjusted):
        if start+offset+length > next_start.get(pitch, float("inf")):
            trim = start+offset+length-next_start[pitch]+.0001
        else:
            trim = 0
        # Preserve the original release on late attacks, including the loop boundary.
        trim = round(max(trim, offset, 0), 5)
        if trim >= length-.03 or trim > .32:
            return {}
        if shift or offset or trim:
            result[str(i)] = [shift, offset, trim]
        next_start[pitch] = start+offset
    return result
