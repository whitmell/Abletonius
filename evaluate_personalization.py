"""Compare three planner configurations on synthetic preferences, without writing to Live."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from knowledge import grounding
from personalization import Profile
from providers import Ollama
from studio import check_targets, plan


def evaluate():
    model = Ollama()
    state = dict(target=[0, "Keys"], tracks=[dict(name="Keys", midi=True)], bar=4,
                 bpm=120, devices=[dict(name="Reverb", params=["Dry/Wet"])],
                 available_effects=["Reverb"], instrument="E-Piano Basic")
    cases = [
        ("Make the piano sound like my moonlit room.", 19),
        ("Set Reverb Dry/Wet to 32 percent on the piano.", 32),
        ("Set my moonlit room piano reverb to 11 percent.", 11),
    ]
    with TemporaryDirectory() as directory:
        profile = Profile(Path(directory))
        try:
            profile.handle("/remember", "moonlit room = piano Reverb Dry/Wet 19 percent", None)
            for label, use_docs, personal in (("Baseline", False, False), ("Retrieval", True, False),
                                               ("Personalized", True, True)):
                passed = 0
                start = time.perf_counter()
                for command, expected in cases:
                    try:
                        docs = grounding(command) if use_docs else ()
                        actions = plan(model, command, dict(state), [], docs, profile if personal else None)
                        check_targets(actions, state, command)
                        ok = actions == [dict(op="set", device="Reverb", param="Dry/Wet", percent=expected)]
                        print(command, actions, flush=True)
                        passed += ok
                    except ValueError as error:
                        print(command, error, flush=True)
                print(f"{label} | {passed}/{len(cases)} exact plans | "
                      f"{(time.perf_counter()-start)/len(cases):.2f} s/request", flush=True)
        finally:
            profile.close()


if __name__ == "__main__":
    evaluate()
