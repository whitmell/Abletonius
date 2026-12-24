"""Phase 3 musical operations. Times are in quarter notes, bars are one-based."""
import math
import random
import re

from scale_walk import COUNTS, MODES, ROOTS
from genres import STYLES, REGGAE, genre, drum_bar, chord_bar, timing


# Sixteenth-grid positions and diatonic scale degrees, repeated per four beats.
PATTERNS = {
    "funk": [(0, 0), (3, 7), (6, 4), (8, 0), (10, 2), (13, 5), (15, 6)],
    "walking": [(0, 0), (4, 2), (8, 4), (12, 5)],
    "disco": [(0, 0), (2, 7), (4, 0), (6, 7), (8, 4), (10, 7), (12, 4), (14, 6)],
    "straight": [(0, 0), (4, 0), (8, 4), (12, 2)],
}
NUMBERS = dict(COUNTS, three=3, five=5, six=6, seven=7, twelve=12, sixteen=16)
ORDINALS = dict(first=1, second=2, third=3, fourth=4, fifth=5, sixth=6, seventh=7, eighth=8)
NUMBER = r"(?:\d+|" + "|".join(NUMBERS) + ")"
ORDINAL = r"(?:\d+(?:st|nd|rd|th)|" + "|".join(ORDINALS) + ")"


def number(token):
    if token in NUMBERS:
        return NUMBERS[token]
    if token in ORDINALS:
        return ORDINALS[token]
    return int(re.sub(r"(st|nd|rd|th)$", "", token))


def bounded(value, low, high, field):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{field} must be between {low} and {high}")
    return value


def scale_for(action, state):
    use_live = state.get("scale_mode", False)
    root = action.get("key") or ("C C# D D# E F F# G G# A A# B".split()[state["root_note"]]
                                 if use_live else "C")
    mode = action.get("mode") or (state["scale_name"] if use_live else "major")
    mode = mode.casefold().replace("natural minor", "minor")
    key = root.casefold().replace("♯", "#").replace("♭", "b")
    if not re.fullmatch("[a-g][#b]?", key) or mode not in MODES:
        raise ValueError("Specify a root and one of: " + ", ".join(MODES))
    pitch_class = (ROOTS[key[0]] + {"": 0, "#": 1, "b": -1}[key[1:]]) % 12
    return 36 + pitch_class - (12 if pitch_class > 7 else 0), MODES[mode]


def bassline(action, state):
    bars, bar = action.get("bars", 4), state["bar"]
    if type(bars) is not int or bars < 1 or not 0 < bars * bar <= 256:
        raise ValueError("Use whole bars with a total length of 1-256 beats")
    style = action.get("style", "straight").casefold()
    style = genre(style) or style
    profile = STYLES.get(style)
    if not profile and style not in PATTERNS:
        raise ValueError("Choose a bass style: " + ", ".join(sorted(PATTERNS.keys() | STYLES.keys())))
    if profile and bar != 4:
        raise ValueError("Genre patterns currently require 4/4. Try funk or walking for other meters.")
    swing = bounded(action.get("swing", profile.swing if profile else .5), .5, .75, "Swing")
    sync = bounded(action.get("syncopation", .75 if style == "funk" else 0), 0, 1, "Syncopation")
    human = bounded(action.get("humanization", .12), 0, 1, "Humanization")
    variation = bounded(action.get("variation", .3), 0, 1, "Variation")
    seed = action.get("seed", 0)
    if type(seed) is not int:
        raise ValueError("Use an integer seed")
    rng = random.Random(seed)
    tonic, intervals = scale_for(action, state)
    notes = []
    for measure in range(bars):
        events = {}
        for cycle in range(math.ceil(bar / 4)):
            for tick, degree in (profile.bass if profile else PATTERNS[style]):
                t = 4 * cycle + timing(tick, swing)
                if profile:
                    degree += profile.roots[measure % 4]
                if t >= bar:
                    continue
                if tick and tick % 4 == 0 and rng.random() < sync:
                    t -= .25
                if tick and measure and rng.random() < variation:
                    degree += rng.choice((-2, -1, 1, 2))
                events[t] = degree
        starts = sorted(events)
        for i, t in enumerate(starts):
            octave, idx = divmod(events[t], len(intervals))
            pitch = tonic + octave * 12 + intervals[idx]
            if profile and pitch > 55:
                pitch -= 12
            gap = (starts[i+1] if i+1 < len(starts) else bar) - t
            delay = min(gap / 4, rng.random() * .045 * human) if t else 0
            gate = .62 if style == "funk" else .9
            if profile:
                gate = .74 if profile.family == REGGAE else .95 if style in ("liquid", "trap") else .8
            velocity = round((94 if t == 0 else 83 if t % 1 == 0 else 72) + rng.uniform(-12, 12) * human)
            notes.append([pitch, measure * bar + t + delay, (gap - delay) * gate, velocity])
    return dict(op="clip", beats=bars * bar, notes=notes)


def genre_parts(action, state):
    style = genre(action["style"]) or action["style"]
    if style not in STYLES:
        raise ValueError("Use /styles for supported genre names")
    g = STYLES[style]
    bars = action.get("bars", 4)
    if type(bars) is not int or not 1 <= bars <= 32 or state["bar"] != 4:
        raise ValueError("Choose 1-32 bars in 4/4 for genre grooves")
    part = action.get("part", "groove")
    swing = bounded(action.get("swing", g.swing), .5, .75, "Swing")
    tonic, intervals = scale_for(action, state)
    def clip(role):
        if role == "bass":
            return bassline(action, state)
        notes = []
        for i in range(bars):
            if role == "drums":
                notes.extend(drum_bar(style, i, i % 4 == 3 or i == bars-1, swing))
            elif role == "keys":
                notes.extend(chord_bar(style, i, tonic, intervals, swing))
            else:
                raise ValueError("Choose drums, bass, keys or groove")
        return dict(op="clip", beats=4*bars, notes=sorted(notes, key=lambda n: n[1]))
    actions = [dict(op="tempo", bpm=bounded(action["bpm"], 20, 999, "Tempo"))] if "bpm" in action else []
    if part != "groove":
        return actions + [clip(part)]
    instruments = action.get("instruments", [g.kit, g.instrument, "E-Piano Basic"])
    for role, name, preset in zip(("drums", "bass", "keys"), ("Drums", "Bass", "Keys"), instruments):
        actions.extend([dict(op="create", kind="midi", name=name),
                        dict(op="instrument", name=preset), clip(role)])
    return actions


def genre_request(text):
    style = genre(text)
    if not style or not re.search(r"\b(build|make|write|give|generate|create|compose|program)\b", text):
        return None
    if re.search(r"\b(instead|replace|only on|don't|no|without|effect|reverb|delay|except|"
                 r"transpose|edit|variation|existing|guitar|vocal|sax|trumpet)\b", text):
        return None
    count = re.search(rf"\b({NUMBER})[ -]bars?\b", text)
    key = re.search(r"\b([a-g][#b]?)\s+(?:natural )?(" + "|".join(MODES) + r")\b", text)
    bpm = re.search(r"\b(\d+)\s*(?:bpm|beats per minute)\b", text)
    action = dict(op="groove", style=style, bars=number(count[1]) if count else 4)
    if key:
        action.update(key=key[1], mode=key[2])
    if bpm:
        action["bpm"] = int(bpm[1])
    swing = re.search(r"(\d+)\s*(?:%|percent)\s+swing", text)
    if swing:
        action["swing"] = int(swing[1])/100
    if re.search(r"\b(use|using|load|kit|preset|instrument)\b", text):
        if all(n in text for n in ("808 core kit", "abel bass", "grand piano")):
            action["instruments"] = ["808 Core Kit", "Abel Bass", "Grand Piano"]
        else:
            return None
    # Remove the genre name before deciding whether "bass" describes a part.
    parts = re.sub(r"drum\s*(and|&|n|'n')\s*bass", "", text)
    roles = [name for name, pattern in (("drums", r"\bdrums?\b"), ("bass", r"\bbass(?:line)?\b"),
                                        ("keys", r"\b(keys|chords?|piano|skank)\b"))
             if re.search(pattern, parts)]
    if len(roles) == 2 and not re.search(r"\b(groove|arrangement)\b", parts):
        return None
    if re.search(r"\b(separate|new) (?:midi )?tracks\b", parts) or "full groove" in parts or len(roles) == 3:
        role = "groove"
    elif re.search(r"\btracks?\b", parts):
        return None
    elif re.search(r"\b(groove|arrangement)\b", parts):
        role = roles[0] if len(roles) == 1 and "groove" in parts else "groove"
    elif roles:
        role = roles[0]
    elif re.search(r"\bbeat\b", parts):
        role = "drums"
    else:
        return None
    action["part"] = role
    return action


def bar_range(text):
    found = re.search(rf"\bbars?\s+({NUMBER})(?:\s*(?:through|to|and|-)\s*({NUMBER}))?\b", text)
    if found:
        return number(found[1]), number(found[2] or found[1])
    found = re.search(rf"\b({ORDINAL})(?:\s+(?:through|to|and)\s+({ORDINAL}))?\s+bars?\b", text)
    if found:
        return number(found[1]), number(found[2] or found[1])
    if re.search(r"\b(last|final) bar\b", text):
        return -1, -1
    if re.search(r"\b(bars?|measures?)\b", text):
        raise ValueError("Specify the edit range as bar 4 or bars 2 through 4.")
    return 1, None


def musical_request(command):
    """Common single intents work without an LLM, including spoken follow-ups."""
    text = command.lower().strip(" .!?").replace(" sharp ", "# ").replace(" flat ", "b ")
    request = genre_request(text)
    if request:
        return request
    if re.search(r"\b(track|tracks|instrument|bpm|reverb|delay|load|drums|piano|don't|not)\b", text):
        return None
    if re.search(r"\bbass ?line\b", text) and not re.search(
            r"\b(variation|transpose|edit|keep|walks?|notes?|octave|swing|change|bars? \d)\b", text):
        count = re.search(rf"\b({NUMBER})[ -]bars?\b", text)
        key = re.search(r"\b([a-g][#b]?)\s+(" + "|".join(MODES) + r")\b", text)
        if not key or not count:
            return None
        style = next((v for k, v in (("funk", "funk"), ("hip hop", "hip-hop"),
                      ("hip-hop", "hip-hop"), ("walking", "walking"), ("disco", "disco"),
                      ("straight", "straight")) if k in text), None)
        if not style and "syncopat" not in text:
            return None
        return dict(op="bassline", key=key[1], mode=key[2], bars=number(count[1]),
                    style=style or "funk", syncopation=.75 if "syncopat" in text else 0,
                    humanization=.15, variation=.3)
    if re.search(r"\b(write|create|generate|build|compose)\b", text) and "variation" not in text:
        return None
    if re.search(r"\bswing\b", text):
        kind = "swing"
    elif re.search(r"\b(humanize|humanise)\b", text):
        kind = "humanize"
    elif re.search(r"\b(variation|vary)\b", text) or (
            re.search(r"\b(change|rewrite)\b", text) and re.search(r"\bbars?\b", text)):
        kind = "vary"
    elif re.search(r"\b(octave|semitones?)\b", text) and re.search(r"\b(up|down)\b", text):
        kind = "transpose"
    else:
        return None
    if "keep" in text and " and " in text:
        text = text.rsplit(" and ", 1)[-1]
        text = re.sub(rf"\b({ORDINAL})(?=\s+(up|down)\b)", r"\1 bar", text)
        if not re.search(r"\bbars?\b", text):
            raise ValueError("Which bars should change? Try bars 2 through 4.")
    start, end = bar_range(text)
    percent = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", text)
    result = dict(op="edit", kind=kind, first=start)
    if end is not None:
        result["last"] = end
    if kind == "transpose":
        units = re.search(rf"({NUMBER})\s+semitones?", text)
        if not units and "octave" not in text:
            raise ValueError("Specify the number of semitones")
        result["amount"] = (-1 if "down" in text else 1) * (number(units[1]) if units else 12)
    elif percent:
        result["amount"] = float(percent[1]) / 100
    elif kind == "swing":
        result["amount"] = -.05 if "less" in text else .05
    return result


def edit_notes(source, action):
    """Return indexed changes only. Use note onset to determine bar membership."""
    bar, beats = source["bar"], source["beats"]
    count = math.ceil(beats / bar - 1e-8)
    first, last = action.get("first", 1), action.get("last", count)
    if first == last == -1:
        first = last = count
    if type(first) is not int or type(last) is not int or not 1 <= first <= last <= count:
        raise ValueError(f"Choose a range within bars 1-{count}")
    low, high = (first - 1) * bar, min(last * bar, beats)
    kind = action["kind"]
    amount = action.get("amount", .3)
    if kind == "transpose":
        if type(amount) is not int or not -48 <= amount <= 48:
            raise ValueError("Transpose by an integer between -48 and 48 semitones")
    elif kind == "swing":
        if amount not in (-.05, .05):
            bounded(amount, .5, .75, "Swing ratio")
    elif kind in ("humanize", "vary"):
        bounded(amount, 0, 1, "Amount")
    else:
        raise ValueError("Unsupported clip edit")
    rng = random.Random(action.get("seed", 0))
    changes = []
    for i, (pitch, start, duration, velocity) in enumerate(source["notes"]):
        if not low <= start < high:
            continue
        new, vel, key = start, velocity, pitch
        if kind == "swing":
            pos = (start % bar) % 1
            # Don't pull straight sixteenth pickups (at .75) onto the eighth grid.
            if not .42 <= pos < .71:
                continue
            target = min(.75, max(.5, pos + amount)) if amount in (-.05, .05) else amount
            new = start - pos + target
        elif kind == "transpose":
            key += amount
        elif kind == "humanize":
            new += rng.uniform(-.04, .04) * amount
            vel += rng.uniform(-15, 15) * amount
        else:
            # Preserve drum mappings and chord voicings. Vary timing, gate and accents.
            offset = (start % bar) % 1
            if offset > .1:
                new += (.18 if offset < .5 else -.16) * amount
            vel += (16 if offset >= .5 else -12) * amount
            duration *= 1 - amount * (.36 if offset < .5 else .14)
        new = max(low, min(new, high - .001))
        duration = min(duration, high - new)
        vel = max(1, min(127, round(vel)))
        if [key, new, duration, vel] != source["notes"][i]:
            changes.append([i, key, new, duration, vel])
    if not changes:
        raise ValueError("No matching notes would change. Select another range or amount.")
    return changes


def spoken_command(text):
    """Translate a spoken shortcut without rewriting ordinary requests or preset names."""
    line = text.strip().rstrip(".!?,")
    prefix = re.match(r"(?:slash\b[\s,:-]*/?|/)\s*", line, re.I)
    if prefix:
        line = line[prefix.end():]
    elif not re.match(r"groove[\s,:]+[a-g](?:[#♯b♭]|[- ](?:sharp|flat))?\s+", line, re.I):
        return text
    line = re.sub(r"^end preview\b", "endpreview", line, flags=re.I)
    line = re.sub(r"^index sounds\b", "indexsounds", line, flags=re.I)
    line = re.sub(r"^index status\b", "indexstatus", line, flags=re.I)
    line = re.sub(r"^check mix\b", "checkmix", line, flags=re.I)
    head, _, args = line.partition(" ")
    op = head.casefold().rstrip(",:")
    args = args.strip(" ,:")
    if op == "refine" or (op == "prefer" and args.casefold().startswith("pass ")):
        args = re.sub(r"\b" + NUMBER + r"\b", lambda m: str(number(m[0])), args.casefold())
        args = re.sub(r"\bzero\b", "0", args)
    if op in ("groove", "bass", "drums", "keys"):
        fields = re.sub(r"[\s,:]+", " ", args.casefold())
        fields = re.sub(r"^([a-g])[- ]sharp\b", r"\1#", fields)
        fields = re.sub(r"^([a-g])[- ]flat\b", r"\1b", fields)
        fields = fields.replace("harmonic minor", "harmonic-minor")
        fields = re.sub(r"[- ]bars?\b", "", fields)
        fields = re.sub(r"\s*bpm$", "", fields)
        match = re.fullmatch(r"(\S+) (\S+) (" + NUMBER + r") (.+?)(?: (?:at )?(\d+))?", fields)
        if not match:
            raise ValueError(f"Say slash {op}, F minor, four, liquid, 172. Say slash styles for options.")
        key, mode, bars, style, bpm = match.groups()
        style = re.sub(r"^1[ -]drop\b", "one drop", style)
        style = re.sub(r"^2[ -]step\b", "two step", style)
        style = re.sub(r"^(liquid|neurofunk|jungle) (?:drum and bass|dnb)$", r"\1", style)
        style = genre(style, exact=True) or style
        if style not in STYLES and not (op == "bass" and style in PATTERNS):
            raise ValueError("Unknown style. Say slash styles for options.")
        args = f"{key} {mode} {number(bars)} {style}" + (f" {bpm}" if bpm else "")
    elif op in ("vary", "swing", "transpose", "humanize", "tempo", "select"):
        if op != "select" or args.casefold() in NUMBERS:
            args = re.sub(r"\b" + NUMBER + r"\b", lambda m: str(number(m[0])), args.casefold())
            args = re.sub(r"\s*(?:percent|%|bpm)\b|bars? |,", "", args)
            args = re.sub(r" (?:to|through) ", "-", args.replace("minus ", "-"))
    return f"/{op} {args}".rstrip()


def local_music(command):
    words = command.casefold().split()
    op = words[0][1:]
    if op in ("bass", "groove", "drums", "keys"):
        if not 5 <= len(words) <= 6:
            raise ValueError(f"Use /{op} E dorian 4 liquid [BPM]. See /styles.")
        _, key, mode, bars, style, *tempo = words
        if op == "bass" and not tempo:
            return dict(op="bassline", key=key, mode=mode.replace("-", " "), bars=int(bars), style=style)
        result = dict(op="groove", part=op, key=key, mode=mode.replace("-", " "), bars=int(bars), style=style)
        if tempo:
            result["bpm"] = int(tempo[0])
        return result
    fields = words[1:]
    result = dict(op="edit", kind=op)
    if op != "vary":
        if not fields:
            raise ValueError(f"Specify an amount for /{op} followed by an optional bar range.")
        amount = fields.pop(0)
        result["amount"] = int(amount) if op == "transpose" else float(amount.rstrip("%")) / 100
    if fields:
        if len(fields) != 1 or not re.fullmatch(r"[1-9]\d*(?:-[1-9]\d*)?", fields[0]):
            raise ValueError("Use a bar number or inclusive range such as 2-4.")
        start, _, end = fields[0].partition("-")
        result.update(first=int(start), last=int(end or start))
    return result


def style_list():
    return "\n".join(f"{style:12} {g.family:14} {g.tempo} BPM  |  {g.kit} + {g.instrument}"
                     for style, g in STYLES.items()) + "\nBass only: funk, straight, disco, walking"
