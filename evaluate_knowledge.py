"""Phase 2 evaluation. Real local models, synthetic track, no Live commands."""
from knowledge import grounding, lookup
from providers import Ollama
from studio import plan, check_targets

STATE = dict(target=[0, "Guitar"], tracks=[dict(name="Guitar", midi=False)],
             bpm=120, bar=4, available_effects=["Reverb", "Delay"],
             devices=[dict(name="Reverb", params=["Decay Time", "Dry/Wet"])])


def compare(model, command, use_docs):
    docs = grounding(command) if use_docs else []
    try:
        actions = plan(model, command, STATE, [], docs)
        check_targets(actions, STATE, command)
        return actions
    except ValueError as exc:
        return str(exc)


def main():
    model = Ollama()
    results = []
    for question, tokens in [
        ("How many tracks does Live 12 Intro support?", ["16", "206407024"]),
        ("How do I insert a MIDI track on Windows?", ["ctrl", "shift", "commands-for-tracks"]),
        ("What does Reverb decay do?", ["decay", "live-audio-effect-reference"]),
    ]:
        answer = lookup(question, model)
        print(question, answer, flush=True)
        results.append(all(t in answer.casefold() for t in tokens))
    ambient = "Make this guitar sound like it's floating in space, with a long ambient decay."
    for query in (ambient, "Add Echo", "Set Reverb Dry/Wet to 25 percent"):
        baseline = compare(model, query, False)
        grounded = compare(model, query, True)
        print(query, "\nWithout retrieval:", baseline, "\nWith retrieval:", grounded, flush=True)
        if query == ambient:
            results.append(isinstance(grounded, list) and
                           all(a["op"] == "set" for a in grounded) and
                           {"Decay Time", "Dry/Wet"} <= {a["param"] for a in grounded})
        elif query == "Add Echo":
            results.append(isinstance(grounded, str) and "not in Live" in grounded)
        else:
            results.append(grounded == [dict(op="set", device="Reverb", param="Dry/Wet", percent=25)])
    print(f"{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
