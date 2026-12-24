"""Bounded, local comparison of a Live recreation against its source passage."""
from copy import deepcopy
import json
import math
import time
from types import SimpleNamespace

import numpy as np

from acoustic import describe
from alignment import align, profile
from playback import record
from Abletonius import publish, name_key
from note_matching import edits
from musical_score import character, score_parts, personalized_score


def assess(sketch, samples, rate):
    seconds = sketch.beats*60/sketch.bpm
    passage, lag, correlation = align(sketch.pattern, samples, rate, seconds, max_lag=1.5)
    if correlation < .25:
        raise ValueError("Weak match. Check /output and silence other applications.")
    observed = describe(passage, rate)
    peak, bands = profile(passage, rate)
    target = sketch.mix
    delta = bands-np.array(target["bands"])
    pitch = float(12*np.log2(peak/sketch.low_peak))
    width = observed["width"]-target["width"]
    crest = observed["crest"]-target["crest"]
    # Level-independent. Raising the monitor volume must not improve the score.
    error = float(abs(delta).sum())
    extra = {}
    if "character" in target:
        heard = character(passage, rate, sketch.beats)
        parts = score_parts(target["character"], heard, error, pitch, width, crest)
        score = sum(parts.values())
        extra = dict(components=parts, span=heard["span"]-target["character"]["span"])
    else:
        # Previously saved sessions lack a beat-relative reference.
        score = error + min(12, abs(pitch)) + 10*abs(width) + .65*abs(crest) + 12*(1-correlation)
    return dict(**extra, score=score, bands=delta.tolist(), error=error, pitch=pitch, width=width,
                crest=crest, correlation=correlation, lag=lag, peak=observed["peak"])


def proposals(metrics, controls, current):
    """Try distinct corrections against the best pass, never accumulate unbounded deltas."""
    sub, bass, mid, high = metrics["bands"]
    def trial(*items):
        result = deepcopy(current)
        for role, key, amount, limit in items:
            if key not in controls.get(role, ()) or not amount:
                continue
            base = current.get(role, {}).get(key, 0)
            result.setdefault(role, {})[key] = round(max(-limit, min(limit, base+amount)), 3)
        return result

    def step(error, scale, limit):
        return -max(-limit, min(limit, error*scale))

    # Only lower levels on a near-clipping capture.
    if metrics["peak"] > -1:
        yield trial(*[(r, "level", -2, 4) for r in controls])
        return
    tonal = [r for r in ("Harmony", "Lead") if r in controls]
    yield trial(("Drums", "hats", round(step(high, 2.5, 6)), 12),
                ("Drums", "high", step(high, .45, 1.2), 3),
                *[(r, "width", step(metrics["width"], 25, 4), 6) for r in tonal])
    yield trial(("Bass", "level", step(sub+bass, .16, 1.3), 4),
                *[(r, "level", step(mid, .2, 1.25), 4) for r in tonal])
    dynamics = .5*(metrics["crest"]+metrics.get("span", metrics["crest"]))
    yield trial(("Drums", "compression", -step(dynamics, 2, 10), 15),
                ("Drums", "level", step(high, .25, .8), 4),
                *[(r, "brightness", step(high, 1.5, 4), 5) for r in tonal])


class Session:
    def __init__(self, sketch, token, live, path=None):
        self.sketch, self.token, self.live = sketch, token, live
        self.path = path
        self.passes = []
        self.best = 0
        self.corrections = {}
        self.alternatives = {}

    def configure(self, actions, alternatives):
        self.alternatives = alternatives
        original = self.send("refine_notes")
        for action in actions:
            if action["op"] == "create":
                role = action["name"][4:]
            if action["op"] == "instrument" and role in (self.sketch.evidence or {}):
                octave = 12 if name_key(action["name"]) == name_key("Sub Sub Bass") else 0
                fixes = edits(self.sketch.evidence[role], original[role], octave, role == "Drums")
                if fixes:
                    self.corrections[role] = fixes

    def candidates(self, winner, controls, metrics, iteration):
        """Spend the first passes on corrections, auditioning and a mix adjustment."""
        if metrics["peak"] >= -1:
            yield from proposals(metrics, controls, winner)
            return
        if self.corrections:
            candidate = deepcopy(winner)
            for role, fixes in self.corrections.items():
                candidate.setdefault(role, {})["notes"] = fixes
            yield candidate
        options = list(proposals(metrics, controls, winner))
        if self.alternatives:
            first = 2 if self.corrections else 1
            if iteration == first:
                yield options[0]
            if iteration == first+1 and "components" in metrics:
                yield options[2]
        if self.alternatives:
            for role in ("Bass", "Harmony", "Lead", "Drums"):
                if role in self.alternatives:
                    candidate = deepcopy(winner)
                    candidate.setdefault(role, {})["alternate"] = 1
                    yield candidate
        offset = (iteration-1) % len(options)
        yield from options[offset:]+options[:offset]

    def save(self):
        if self.path is not None:
            sketch = self.sketch
            data = dict(bpm=sketch.bpm, beats=sketch.beats, mix=sketch.mix,
                        low_peak=sketch.low_peak, pattern=sketch.pattern.tolist())
            publish(self.path, dict(token=self.token, sketch=data, passes=self.passes, best=self.best,
                                    corrections=self.corrections, alternatives=self.alternatives))

    @classmethod
    def resume(cls, path, live):
        data = json.loads(path.read_text(encoding="utf8"))
        data["sketch"]["pattern"] = np.asarray(data["sketch"]["pattern"], dtype=float)
        session = cls(SimpleNamespace(**data["sketch"]), data["token"], live, path)
        session.passes, session.best = data["passes"], data["best"]
        session.corrections = data.get("corrections", {})
        session.alternatives = data.get("alternatives", {})
        session.send("refine_info")
        return session

    def send(self, op, **fields):
        return self.live(dict(op=op, token=self.token, **fields))

    def apply(self, changes, play=False):
        self.send("refine_apply", changes=changes, play=play)

    def restore(self, choice):
        index = {"original": 0, "best": self.best}.get(choice, choice)
        if not str(index).isdigit() or int(index) >= len(self.passes):
            raise ValueError("Choose original, best or a measured pass number.")
        self.apply(self.passes[int(index)][0])
        return f"Restored pass {index}. Playback stopped."

    def scores(self, weights):
        rows = ["Pass | default | personal | lower is closer"]
        for i, (_, metrics) in enumerate(self.passes):
            parts = metrics.get("components")
            if parts:
                rows.append(f"{i:4} | {sum(parts.values()):7.2f} | {personalized_score(parts, weights):8.2f}")
        if len(rows) == 1:
            raise ValueError("Measure passes with the musical score first.")
        return "\n".join(rows)

    def run(self, output, limit=6, on_pass=None, prepare=None, weights=None):
        if not 1 <= limit <= 6:
            raise ValueError("Choose 1–6 refinement passes.")
        info = self.send("refine_info")
        controls = {k: v for k, v in info.items() if not k.startswith("Alt ")}
        if "character" not in getattr(self.sketch, "mix", {}):
            print("Legacy score. Run /reference and /recreate again for musical scoring.")
        loaded = {k[4:] for k in info if k.startswith("Alt ")}
        seconds = math.ceil(self.sketch.beats*60/self.sketch.bpm+1.5)
        print(f"Recording {seconds}s per pass on /output. Stop other audio. Lower error is better.")
        # Keep one stable baseline per recreation. A repeated run starts from
        # the previous winner and measures it again on the selected output.
        initial = self.passes[self.best][0] if self.passes else {}
        winner = initial
        tried = [initial]
        misses = 0
        tested = set()
        try:
            for iteration in range(limit+1):
                if iteration == 0:
                    changes = initial
                else:
                    changes = None
                    for candidate in self.candidates(winner, controls, best_metrics, iteration):
                        if candidate in tried:
                            continue
                        new = next((r for r, v in candidate.items() if v.get("alternate")
                                    and not winner.get(r, {}).get("alternate")), None)
                        fixing = any(v.get("notes") and not winner.get(r, {}).get("notes")
                                     for r, v in candidate.items())
                        experiment = new or ("notes" if fixing else None)
                        if experiment in tested:
                            continue
                        if experiment:
                            tested.add(experiment)
                        if new:
                            plan = self.alternatives[new]
                            print(f"Auditioning {plan[1]['name']} on {new}", flush=True)
                            if new not in loaded:
                                if not prepare or not prepare(new, plan, self.token):
                                    continue
                                loaded.add(new)
                        changes = candidate
                        break
                    if changes is None:
                        break
                    tried.append(changes)
                self.apply(changes)
                time.sleep(.5)
                try:
                    samples, rate, _ = record(output, seconds, trigger=lambda: self.apply(changes, True))
                finally:
                    self.live(dict(op="stop"))
                metrics = assess(self.sketch, samples, rate)
                if weights and metrics.get("components"):
                    metrics["default_score"] = metrics["score"]
                    metrics["score"] = personalized_score(metrics["components"], weights)
                    metrics["weights"] = weights
                    print(f"Personal scoring enabled | default error {metrics['default_score']:.2f}")
                number = len(self.passes)
                self.passes.append((changes, metrics))
                if iteration == 0:
                    baseline = metrics
                if iteration == 0 or (metrics["peak"] < -1 and (
                        best_metrics["peak"] >= -1 or (metrics["score"] < best_metrics["score"]
                        and metrics["correlation"] >= baseline["correlation"]-.04))):
                    misses = 0 if iteration == 0 or best_metrics["score"]-metrics["score"] >= .4 else misses+1
                    self.best, winner, best_metrics = number, changes, metrics
                else:
                    misses += 1
                self.save()
                summary = deepcopy(changes)
                for role, values in summary.items():
                    if "notes" in values:
                        fixes = values.pop("notes").values()
                        values.update(pitches=sum(bool(x[0]) for x in fixes), onsets=sum(bool(x[1]) for x in fixes))
                    if values.pop("alternate", False):
                        values["preset"] = self.alternatives[role][1]["name"]
                print(f"Pass {number} | error {metrics['score']:.2f} | band difference {metrics['error']:.1f} "
                      f"| timing/pitch correlation {metrics['correlation']:.2f} | peak {metrics['peak']:.1f} dBFS "
                      f"| best {self.best} | {summary or 'baseline'}", flush=True)
                if "components" in metrics:
                    print("  Default error contributions | " + " | ".join(
                        f"{k} {v:.2f}" for k, v in metrics["components"].items()), flush=True)
                if on_pass:
                    on_pass(number, samples, rate)
                if misses >= 2 and not (set(self.alternatives)-tested):
                    break
        finally:
            self.apply(winner)
        return f"Kept pass {self.best}. Playback stopped. /refine original or /refine best to switch."
