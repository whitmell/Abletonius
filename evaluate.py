"""Local planner checks on synthetic state. Never executes Live actions."""
import argparse
import statistics
import time
from pathlib import Path

from providers import MODELS, Ollama, Whisper
from studio import plan, prepare_clip

STATE = dict(target=[0, "Bass"], bpm=120, bar=4,
             tracks=[dict(name="Bass", midi=True), dict(name="Keys", midi=True)],
             devices=[dict(name="Abel Bass", params=[])])
CASES = [
    ("Please stop playback", [{"op": "stop"}]),
    ("Set the tempo to 95 beats per minute.", [{"op": "tempo", "bpm": 95}]),
    ("Create an audio track named Vocals", [{"op": "create", "kind": "audio", "name": "Vocals"}]),
    ("Switch to the Keys track", [{"op": "select", "name": "Keys"}]),
    ("Add Reverb", [{"op": "effect", "name": "Reverb"}]),
    ("Find piano instruments", [{"op": "search", "name": "piano"}]),
    ("Rename this track Groove", [{"op": "rename", "name": "Groove"}]),
    ("Create a MIDI track named Drums and load 808 Core Kit",
     [{"op": "create", "kind": "midi", "name": "Drums"}, {"op": "instrument", "name": "808 Core Kit"}]),
    ("Write a one-bar E minor bass line", None),
]


def check(actions, expected):
    if expected is not None:
        return actions == expected or (expected == [{"op": "select", "name": "Keys"}]
                                       and actions == [{"op": "select", "number": 2}])
    if len(actions) != 1 or actions[0]["op"] != "clip":
        return False
    clip = prepare_clip(actions[0])
    return (clip["beats"] == 4 and len(clip["notes"]) >= 2 and
            all(n[0] % 12 in {4, 6, 7, 9, 11, 0, 2} for n in clip["notes"]))


def benchmark(model, cases):
    planner = Ollama(model)
    times, passed = [], 0
    for command, expected in cases:
        start = time.perf_counter()
        try:
            actions = plan(planner, command, STATE, [])
            ok = check(actions, expected)
            detail = "" if ok else str(actions)[:250]
        except (ValueError, KeyError, TypeError) as exc:
            ok, detail = False, str(exc)
        times.append(time.perf_counter() - start)
        passed += ok
        print(model, "PASS" if ok else "FAIL", f"{times[-1]:.2f}s", command, detail, flush=True)
    print(f"{model}: {passed}/{len(times)}, median {statistics.median(times):.2f}s", flush=True)
    return passed == len(times)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", default=MODELS)
    parser.add_argument("--wav", type=Path, help="Recording of 'Set the tempo to 95 beats per minute'")
    args = parser.parse_args()
    cases = CASES.copy()
    if args.wav:
        text = Whisper().transcribe(args.wav.read_bytes())
        print("Local transcript:", text, flush=True)
        cases.append((text, CASES[1][1]))
    results = [benchmark(model, cases) for model in args.models]
    raise SystemExit(0 if all(results) else 1)
