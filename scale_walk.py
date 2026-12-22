"""Compile explicit two-part eighth-note bass walks on the Live beat grid."""
import re


MODES = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "harmonic minor": (0, 2, 3, 5, 7, 8, 11),
}
ROOTS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4, "eight": 8}
CONNECTORS = set("""please create write play make give me a an bass bassline line with in using of
the scale 8th eighth note notes that walk walks goes go and then back key""".split())
KEY = re.compile(r"\b([a-g])([#b]?)\s+(?:natural )?(" + "|".join(MODES) + r")\b")
LEG = re.compile(r"\b(up|down|ascending|descending)\s+(?:the\s+)?(?:scale\s+)?"
                 r"(?:for\s+)?(?:the\s+)?(?:first\s+|next\s+)?"
                 r"(\d+|" + "|".join(COUNTS) + r")[ -]+(?:bars?|measures?)\b")


def scale_walk(command, bar):
    text = re.sub(r"[,.;:!?]", " ", command.casefold())
    text = re.sub(r"\s+", " ", text.replace(" sharp ", "# ").replace(" flat ", "b ")).strip()
    if not re.search(r"\bbass(?: ?line)?\b", text) or not re.search(
            r"\b(?:8th|eighth|1/8)[ -]+notes?\b", text):
        return None
    keys = KEY.findall(text)
    if len(keys) > 1:
        return None
    text = " ".join(KEY.sub("", text).split())
    legs = LEG.findall(text)
    if len(legs) != 2:
        return None
    # Leave compound requests and other musical instructions to the planner.
    remaining = LEG.sub("", text).replace("1/8", "eighth").replace("-", " ")
    if set(remaining.split()) - CONNECTORS:
        return None
    root, accidental, mode = keys[0] if keys else ("c", "", "major")
    tonic = 36 + ROOTS[root] + {"": 0, "#": 1, "b": -1}[accidental]
    intervals = MODES[mode]
    notes = []
    degree = 0
    for direction, count in legs:
        bars = int(count) if count.isdigit() else COUNTS[count]
        steps = bars * bar * 2
        if steps <= 0 or steps != int(steps) or len(notes) + steps > 512:
            raise ValueError("Each phrase must fit whole eighth notes within 256 beats.")
        delta = 1 if direction in ("up", "ascending") else -1
        # Rearticulate the turning point so equal legs return to the tonic.
        for step in range(int(steps)):
            if step:
                degree += delta
            octave, index = divmod(degree, len(intervals))
            pitch = tonic + 12 * octave + intervals[index]
            if not 0 <= pitch <= 127:
                raise ValueError("Scale walk exceeds the MIDI pitch range. Try fewer bars.")
            notes.append([pitch, len(notes) / 2, .5, 84 if len(notes) % 2 == 0 else 72])
    label = f"{root.upper()}{accidental} {mode}"
    if not keys:
        label += " (default)"
    print(f"Scale walk: {label}, {len(notes)} eighth notes over {len(notes)/2:g} beats")
    return dict(op="clip", beats=len(notes) / 2, notes=notes)
