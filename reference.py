"""Build an editable 4/4 Session sketch from a short local recording."""
from dataclasses import dataclass
import re
import numpy as np

from Abletonius import name_key
from playback import read_file, record
from reference_models import pitched, separate
from phrasing import phrase, refine_tones, smooth_grid, sung_notes
from acoustic import database, describe, drum_balance, match
from production import ambience, chain
from alignment import accents, profile
from note_matching import targets
from musical_score import character


def rhythm(stereo):
    """Resolve attacks in low, snare-body and cymbal bands at 10 ms intervals."""
    x = np.pad(stereo.mean(axis=0), 882)
    frames = np.lib.stride_tricks.sliding_window_view(x, 1764)[::441]
    window = np.hanning(1764).astype(np.float32)
    spectrum = np.abs(np.fft.rfft(frames * window))**2
    # Leave the kick's upper harmonics out of the snare detector.
    bands = np.sqrt(np.add.reduceat(spectrum, [1, 6, 15, 80, 220], axis=1)[:, [0, 2, 4]])
    strength = np.maximum(0, bands-np.pad(bands, ((3, 0), (0, 0)))[:-3])
    strength /= np.maximum(np.percentile(strength, 99, axis=0), 1e-6)
    strength = np.minimum(strength, 1.6)
    hits = []
    for j, key in enumerate([36, 38, 42]):
        line = strength[:, j]
        peaks = np.flatnonzero((line > .32) & (line == np.max(
            np.lib.stride_tricks.sliding_window_view(np.pad(line, 4), 9), axis=1)))
        for i in peaks:
            area = strength[max(0, i-3):i+4]
            if j == 1 and area[:, 0].max() > line[i]*1.2:
                continue
            if j == 0 and area[:, 1].max() > line[i]*1.5:
                continue
            if j == 2 and area[:, 1].max() > .65:
                continue
            hits.append([key, float(i)/100, .1, int(30+min(line[i], 1)*[68, 57, 35][j])])
    # Distinguish short ghost strokes and cymbals with audible tails.
    floor = np.percentile(bands[:, 2], 25)
    for hit in hits:
        key, t, _, velocity = hit
        i = round(t*100)
        if key == 38 and velocity < 74:
            hit[3] = round(velocity*.72)
        if key == 42 and i+12 < len(bands):
            tail = bands[i+5:i+12, 2]
            attack = bands[i, 2] - floor
            decay = np.median(tail) - floor
            if (attack > .5*floor and .42*attack < decay < .92*attack
                    and strength[i+4:i+12, 2].max() < .3):
                hit[0], hit[2] = 46, .2
    return hits, strength @ [1, .8, .35]


def tempo(pulse):
    centered = pulse - pulse.mean()
    corr = np.correlate(centered, centered, mode="full")[len(pulse)-1:]
    if len(corr) < 400 or corr[0] < .01:
        raise ValueError("No clear pulse. Try a longer passage with a steady beat.")
    corr /= corr[0]
    bpms = np.arange(65, 191)
    lag = 6000/bpms
    score = sum(w*np.interp(lag*k, np.arange(len(corr)), corr)
                for k, w in [(1, 1.), (2, .8), (3, .4), (4, .55)])
    if score.max() < .35:
        raise ValueError("Uncertain beat. Use /reference 16 120 with the known BPM.")
    return int(bpms[score.argmax()])


def grid(notes, origin, bpm, beats, mono=False, drums=False):
    events = {}
    for pitch, seconds, length, velocity in notes:
        actual = (seconds-origin)*bpm/60
        step = round(actual*8)/8
        if step < 0 or step >= beats:
            continue
        # Retain part of the performed offset. Group by grid slot to avoid
        # duplicate triggers without flattening every onset onto the grid.
        start = round(max(0., step + (actual-step)*(.65 if drums else .35)), 5)
        duration = min(beats-start, max(.125, round(length*bpm/60*8)/8))
        slot = (step, None if mono else pitch)
        if slot not in events or events[slot][-1] < velocity:
            events[slot] = [pitch, start, duration, velocity]
    result = []
    previous = {}
    for note in sorted(events.values(), key=lambda n: n[1]):
        key = None if mono else note[0]
        if key in previous:
            last = previous[key]
            if mono and last[0] == note[0] and note[1]-last[1] <= .28 and max(last[2], note[2]) >= .5:
                # Suppress a short duplicate next to a sustained pitch.
                last[2] = max(last[2], note[1]+note[2]-last[1])
                continue
            last[2] = min(last[2], note[1]-last[1])
        result.append(note)
        previous[key] = note
    return result


def sound(role, stereo, notes):
    """Choose sound-alikes by spectral brightness, articulation and stereo spread."""
    mono = stereo.mean(axis=0)
    spread = (stereo[0]-stereo[1]).std() / max(stereo.std(), 1e-7)
    bright = np.diff(mono).std()/max(mono.std(), 1e-7)
    sustain = np.median([n[2] for n in notes])
    if role == "drums":
        return "Drums", ["808 Core Kit" if bright < .23 else "Dry Session Kit", "Boom Bap Kit"], None
    if role == "bass":
        return "Bass", ["Sub Sub Bass" if bright < .03 else "Electric Bass Raw", "Abel Bass"], None
    if role == "vocals":
        return "Lead", ["Basic Retro Lead" if bright > .1 else "Basic Glide Lead",
                        "E-Piano Basic"], ("Reverb", 18 if spread > .35 else 10)
    preset = "Basic Mellow Pad" if sustain >= 1.5 else (
        "Basic Pluck Keys" if sustain < .45 else "Grand Piano" if bright > .14 else "E-Piano Basic")
    # Approximate stereo width separately from long tails.
    if spread > .45 and sustain < 1.5:
        effect = ("Chorus-Ensemble", 14)
    else:
        effect = ("Reverb", 18 if spread > .35 or sustain >= 1.5 else 8)
    return "Harmony", [preset, "E-Piano Basic", "Grand Piano"], effect


@dataclass
class Sketch:
    bpm: int
    beats: int
    parts: list
    origin: float = 0.
    style: str = "4/4"
    detail: str = ""
    features: dict = None
    mix: dict = None
    pattern: object = None
    low_peak: float = None
    evidence: dict = None

    def matched(self, available=None):
        if not self.features:
            return self.parts, {}, {}
        return match(self.parts, self.features, database(), self.beats*60/self.bpm, available)

    def production(self, available=None, mode="match"):
        if mode not in ("match", "classic", "dry"):
            raise ValueError("Use /recreate, /recreate classic or /recreate dry.")
        parts, gains, chosen = self.matched(available)
        for (role, presets, fx), notes in parts:
            target = (self.features or {}).get(role, {})
            processing = chain(role, target, chosen.get(role), fx)
            if mode == "classic":
                processing = chain(role, {}, None, fx)
            elif mode == "dry":
                processing = []
            yield role, presets, notes, gains.get(role), role in chosen, processing

    def report(self):
        rows = [f"Estimate | {self.bpm} BPM | {self.beats//4} bars | {self.style} | "
                f"start {self.origin:.3f}s | 32nd-note grid with timing offsets"]
        if self.detail:
            rows.append(self.detail)
        for name, presets, notes, gain, measured, processing in self.production():
            adjust = " (+12 MIDI for preset)" if name_key(presets[0]) == name_key("Sub Sub Bass") else ""
            level = f" | {gain:.1f} dB" if gain is not None else ""
            basis = "measured" if measured else "estimated"
            rows.append(f"{name} | {len(notes)} notes | {presets[0]}{adjust}{level} ({basis})")
            rows.extend(f"  + {device} | {label}" for device, _, label in processing)
        return "\n".join(rows) + ("\nPresets and effects are approximations. Stop the reference audio. "
                                  "/recreate sets Live's tempo, adds new tracks and launches the clips.")

    def actions(self, names, effects, mode="match"):
        available = {name_key(n) for n in names}
        actions = [dict(op="tempo", bpm=self.bpm)]
        for name, presets, notes, gain, _, processing in self.production(available, mode):
            preset = next((p for p in presets if name_key(p) in available), None)
            if not preset:
                raise ValueError(f"No installed match for {name}. Tried {', '.join(presets)}.")
            actions.extend([dict(op="create", kind="midi", name="Ref " + name),
                            dict(op="instrument", name=preset)])
            if gain is not None:
                actions[-2]["gain_db"] = gain
            for device, params, _ in processing:
                if device not in effects:
                    print(f"Skipping unavailable {device} on {name}.")
                    continue
                actions.append(dict(op="effect", name=device))
                actions.extend(dict(op="set", device=device, param=param, percent=value)
                               for param, value in params.items())
            midi = [n.copy() for n in notes]
            # The factory Sub Sub Bass rendered the test MIDI an octave low.
            # Keep the analysis in concert pitch and compensate only this preset.
            if name_key(preset) == name_key("Sub Sub Bass"):
                for n in midi:
                    n[0] += 12
            actions.append(dict(op="clip", beats=self.beats, notes=midi))
            if name == "Drums":
                actions[-1]["verify_drums"] = True
        return actions

    def alternatives(self, names, effects, mode="match"):
        """Recalculate the sound, routing and gain for the next measured match per role."""
        installed = {name_key(n) for n in names}
        parts, _, selected = self.matched(installed)
        options = {}
        for (role, _, _), _notes in parts:
            if role not in selected:
                continue
            first = name_key(selected[role]["name"])
            remaining = [n for n in names if name_key(n) != first]
            _, _, other = self.matched(installed-{first})
            if role not in other:
                continue
            plan = self.actions(remaining, effects, mode)
            start = next(i for i, a in enumerate(plan) if a.get("name") == "Ref "+role)
            end = next(i for i in range(start, len(plan)) if plan[i]["op"] == "clip")
            plan[start]["name"] = "Alt "+role
            options[role] = plan[start:end+1]
        return options


def transcribe(samples, rate, bpm=None):
    duration = len(samples)/rate
    if not 4 <= duration <= 30 or not np.isfinite(samples).all() or samples.std() < .0001:
        raise ValueError("Use 4–30 seconds of audible music. Check /refoutput.")
    print("Separating reference locally and estimating notes...", flush=True)
    stems = separate(samples, rate)
    audible = {k: x for k, x in stems.items() if x.std() > samples.std() * .057}
    hits, pulse = rhythm(stems["drums"] if "drums" in audible else sum(stems.values()))
    timing = phrase(hits, bpm or tempo(pulse), duration, bpm)
    origin, bars, bpm = timing.start, timing.bars, timing.bpm
    details = []
    if timing.pulse != bpm:
        details.append(f"Interpreted {timing.pulse} BPM pulse at {bpm} BPM from drum accents.")
    parts, features, evidence = [], {}, {}
    for role, stereo in audible.items():
        raw = hits if role == "drums" else pitched(stereo, role)
        if role in ("bass", "other"):
            raw = refine_tones(stereo, role, raw, origin, bpm, bars*4)
        if role == "vocals":
            raw = sung_notes([n for n in raw if origin <= n[1] < origin+bars*240/bpm])
            if not raw:
                details.append("Skipped possible speech or weak vocal fragments.")
        notes = grid(raw, origin, bpm, bars*4, role in ("bass", "vocals"), role == "drums")
        if role in ("bass", "other"):
            notes = smooth_grid(notes, bpm, bars*4, role == "bass")
        if notes:
            region = stereo[:, round(origin*44100):round((origin+bars*240/bpm)*44100)]
            spec = sound(role, region, notes)
            evidence[spec[0]] = targets(region, notes, bpm, spec[0], hits, origin)
            features[spec[0]] = dict(describe(region.T, 44100), beats=bars*4)
            if role in ("other", "vocals"):
                features[spec[0]]["space"] = ambience(region, notes, bpm)
            if role == "other":
                features[spec[0]]["short_articulation"] = bool(np.median([n[2] for n in notes])*60/bpm < .4)
            if role == "drums":
                features[spec[0]]["hits"] = drum_balance(region, notes, bpm)
            parts.append((spec, notes))
    if not parts:
        raise ValueError("No reliable notes. Try a clearer passage.")
    sketch = Sketch(bpm, bars*4, parts, origin, timing.style, " ".join(details), features)
    passage = samples[round(origin*rate):round((origin+bars*240/bpm)*rate)]
    sketch.mix = describe(passage, rate)
    sketch.mix["character"] = character(passage, rate, sketch.beats)
    sketch.evidence = evidence
    sketch.pattern = accents(passage, rate)
    sketch.low_peak = float(profile(passage, rate)[0])
    return sketch


def capture_reference(args, selected):
    match = re.fullmatch(r"(\d+)(?: seconds?)?(?: (?:at )?(\d+)(?: bpm)?)?", args or "16", re.I)
    if match:
        seconds, bpm = match.groups()
        if not 4 <= int(seconds) <= 30 or bpm and not 40 <= int(bpm) <= 240:
            raise ValueError("Use /reference SECONDS [BPM], 4–30 seconds and 40–240 BPM.")
        try:
            samples, rate, _ = record(selected, int(seconds))
        except (ValueError, OSError) as exc:
            raise ValueError("Check /refoutput. Start playback a few seconds before /reference "
                             f"and keep it playing through capture. {exc}") from exc
        print("Capture complete. You can stop the source.", flush=True)
        return transcribe(samples, rate, int(bpm) if bpm else None)
    samples, rate, _ = read_file(args)
    return transcribe(samples, rate)
