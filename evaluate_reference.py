"""Reference regression benchmark. Never writes to Live or the WAVs."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path

import numpy as np

from Abletonius import name_key
from playback import read_file
from alignment import accents, align, profile
from acoustic import describe
from musical_score import character, score_parts
from reference import transcribe
from studio import prepare_clip


FILES = {
    "reference-track.wav": "73058d5962f402aa67b8c139a30ae9fd66b2e51f0c89f7531c74a4d63b6a3c43",
    "abletonius-ref-test-1.wav": "521fb14c7bb7d9221803540a5e703c9d876508d5eb340ee93aef56697103a7d7",
    "abletonius-ref-test-2.wav": "0ffcd7db3b080f6c5704a6476bcdc6027b38132e59ff2a4327c4540d46e237b4",
}
DEFAULT = Path(__file__).resolve().parent / "tests" / "reference"
SECONDS = 32*60/174


def aligned(pattern, samples, rate):
    passage, delay, score = align(pattern, samples, rate, SECONDS)
    print(f"  Matched at {delay:.2f}s | rhythm and pitch correlation {score:.2f}")
    return passage


def compare(label, source, candidate):
    peak, bands = candidate
    distances = np.array([abs(12*np.log2(peak/source[0])), np.abs(bands-source[1]).sum()])
    print(f"{label} | median low peak {peak:g} Hz | energy % {bands.round(1)}")
    print(f"  Distance to source | low peak {distances[0]:.2f} semitones "
          f"| total absolute band difference {distances[1]:.1f} points")
    return distances


def check_sketch(sketch):
    roles = {part[0]: notes for part, notes in sketch.parts}
    drums = roles.get("Drums", [])
    print("Drum MIDI counts", dict(Counter(n[0] for n in drums)))
    # Manually checked recurring two-step accents in this excerpt, in quarter notes.
    def matched(key, offsets):
        hits = [t for k, t, _, v in drums if k == key and v >= 70]
        return sum(any(abs(t-bar*4-pos) < .1 for t in hits)
                   for bar in range(8) for pos in offsets)

    kicks, snares = matched(36, [0, 2.5]), matched(38, [1, 3])
    print(f"Accents within 0.1 beat | kick {kicks}/16 | snare {snares}/16")
    checks = {
        "tempo": abs(sketch.bpm-174) <= 1,
        "downbeat": abs(sketch.origin-.48) < .05,
        "phrase": sketch.beats == 32,
        "parts without speech lead": set(roles) == {"Drums", "Bass", "Harmony"},
        "kick and snare positions": min(kicks, snares) >= 14,
        "closed hats": sum(n[0] == 42 for n in drums) >= 32,
        "ghost snares": sum(k == 38 and v < 60 for k, _, _, v in drums) >= 8,
        "timing offsets": any(abs(n[1]*8-round(n[1]*8)) > .02 for n in drums),
    }
    for role in ("Bass", "Harmony"):
        notes = roles.get(role, [])
        checks[role+" phrasing"] = 12 <= len(notes) <= 30 and sum(n[2] < .3 for n in notes) <= 2
    checks["opening bass sustain"] = any(
        pitch == 37 and t <= .1 and d >= 2.5 for pitch, t, d, _ in roles.get("Bass", []))
    names = [sound[1][0] for sound, _ in sketch.matched()[0]]
    effects = ["Channel EQ", "Compressor", "Saturator", "Delay", "Reverb", "Chorus-Ensemble", "Utility"]
    actions = sketch.actions(names, effects)
    checks["effect ranges"] = all(0 <= a["percent"] <= 100 for a in actions if a["op"] == "set")
    checks["dry MIDI parity"] = ([a for a in actions if a["op"] == "clip"] ==
                                 [a for a in sketch.actions(names, effects, "dry") if a["op"] == "clip"])
    for action in actions:
        if action["op"] == "create":
            track = action["name"]
            checks[track+" gain"] = -48 <= action["gain_db"] <= 0
        elif action["op"] == "instrument":
            preset = action["name"]
        elif action["op"] == "clip":
            prepare_clip(action)
            if track == "Ref Drums":
                checks["drum routing guard"] = action.get("verify_drums")
            if track == "Ref Bass":
                # Concert-pitch targets from the first phrase, independently
                # measured at about 69 and 55 Hz. Check the outgoing MIDI too.
                octave = 12 if name_key(preset) == name_key("Sub Sub Bass") else 0
                for beat, pitch in [(1, 37), (7, 33)]:
                    checks[f"bass near beat {beat}"] = any(
                        abs(p-pitch-octave) <= 1 and t-.1 <= beat < t+d+.1
                        for p, t, d, _ in action["notes"])
    failures = [key for key, passed in checks.items() if not passed]
    if failures:
        raise SystemExit("Regression: " + ", ".join(failures))
    print(f"Passed {len(checks)} transcription and routing checks.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=DEFAULT)
    parser.add_argument("--candidate", type=Path, action="append", default=[], help="Additional render (up to 120s)")
    args = parser.parse_args()
    for name, digest in FILES.items():
        path = args.folder / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Missing or changed benchmark WAV: {path}")
    original, first, second = FILES
    x, rate, _ = read_file(str(args.folder / original))
    offset = round(.486*rate)
    passage = x[offset:offset+round(SECONDS*rate)]
    source = profile(passage, rate)
    mix = describe(passage, rate)
    reference = character(passage, rate, 32)
    pattern = accents(passage, rate)
    print(f"Original | median low peak {source[0]:g} Hz | energy % {source[1].round(1)}")
    def evaluate(path):
        data, r, _ = read_file(str(path), max_seconds=120)
        loop = aligned(pattern, data, r)
        distances = compare(path.name, source, profile(loop, r))
        observed = describe(loop, r)
        parts = score_parts(reference, character(loop, r, 32), distances[1], distances[0],
                            observed["width"]-mix["width"], observed["crest"]-mix["crest"])
        print(f"  Musical error {sum(parts.values()):.2f} | " +
              " | ".join(f"{k} {v:.2f}" for k, v in parts.items()))
        return distances
    one, two = evaluate(args.folder / first), evaluate(args.folder / second)
    if not (one[0] > 8 and two[0] < 1 and two[1] < one[1]):
        raise SystemExit("Baseline measurement changed. Check alignment and audio analysis.")
    for path in args.candidate:
        current = evaluate(path)
        print("Change in error vs Test 2 (negative is closer) | "
              f"{current[0]-two[0]:+.2f} semitones | {current[1]-two[1]:+.1f} points")
    sketch = transcribe(x, rate)
    print(sketch.report())
    check_sketch(sketch)


if __name__ == "__main__":
    main()
