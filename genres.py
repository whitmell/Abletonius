"""Original 4/4 rhythm-section sketches. Positions are zero-based sixteenth steps."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Groove:
    family: str
    tempo: int
    kit: str
    instrument: str
    kicks: tuple
    snares: tuple
    ghosts: tuple
    bass: tuple
    roots: tuple
    swing: float = .5


DNB = "drum and bass"
REGGAE = "reggae"
HIP = "hip-hop"
DRY = "Dry Session Kit"
REESE = "Basic Reese Bass"
ELECTRIC = "Electric Bass Raw"
SUB = "Hip-Hop Sub Bass"
BOOM = "Boom Bap Kit"
BACKBEAT = (4, 12)
STYLES = {
    "two-step": Groove(DNB, 174, DRY, REESE, (0,10), BACKBEAT, (7,15),
                       ((0,0),(6,7),(10,0),(14,4)), (0,0,5,6)),
    "liquid": Groove(DNB, 172, DRY, "Sub Sub Bass", (0,10), BACKBEAT, (3,7,13),
                     ((0,0),(7,4),(10,7),(15,2)), (0,5,2,6)),
    "jungle": Groove(DNB, 165, DRY, SUB, (0,6,10,15), BACKBEAT, (2,5,7,9,11,14),
                     ((0,0),(6,0),(11,4)), (0,0,3,4)),
    "neurofunk": Groove(DNB, 174, DRY, "Complex Reese Bass", (0,10), BACKBEAT, (6,11),
                        ((0,0),(3,7),(6,1),(8,0),(11,7),(14,6)), (0,0,1,0)),
    "one-drop": Groove(REGGAE, 74, DRY, ELECTRIC, (8,), (8,), (),
                       ((0,0),(3,2),(6,4),(10,7),(14,4)), (0,3,0,4), .54),
    "rockers": Groove(REGGAE, 78, DRY, ELECTRIC, (0,8), (8,), (15,),
                      ((0,0),(4,4),(7,7),(10,4),(13,2)), (0,3,4,3), .54),
    "steppers": Groove(REGGAE, 80, DRY, ELECTRIC, (0,4,8,12), (8,), (6,),
                       ((0,0),(5,2),(8,4),(11,7),(14,4)), (0,0,3,4), .52),
    "dub": Groove(REGGAE, 72, DRY, "Sub Sub Bass", (8,), (8,), (15,),
                  ((0,0),(5,4),(10,2)), (0,0,3,0), .55),
    "boom-bap": Groove(HIP, 93, BOOM, ELECTRIC, (0,6,9,14), BACKBEAT, (3,11),
                       ((0,0),(6,4),(9,7),(14,2)), (0,5,3,4), .58),
    "lo-fi": Groove(HIP, 85, "808 Core Kit", "Abel Bass", (0,3,9,14), BACKBEAT, (7,11),
                    ((0,0),(3,4),(6,2),(9,6),(14,4)), (0,5,3,4), .57),
    "trap": Groove(HIP, 140, "808 Core Kit", SUB, (0,5,10,14), (8,), (),
                   ((0,0),(5,0),(10,4),(14,7)), (0,0,5,4)),
    "hip-hop": Groove(HIP, 90, BOOM, SUB, (0,6,10), BACKBEAT, (7,),
                      ((0,0),(6,4),(10,0),(14,2)), (0,5,3,4), .55),
}


def genre(text, *, exact=False):
    text = re.sub(r"[-–]", " ", text.casefold())
    match = re.fullmatch if exact else re.search
    for pattern, name in (
        (r"liquid(?: funk)?", "liquid"), ("neuro ?funk", "neurofunk"), ("jungle", "jungle"),
        ("one ?drop", "one-drop"), ("rockers", "rockers"), ("steppers", "steppers"),
        ("dub", "dub"), ("boom ?bap", "boom-bap"), ("lo[w]? ?fi", "lo-fi"), ("trap", "trap"),
        (r"drum\s*(?:and|&|n|'n')\s*bass|d\s*(?:n|&)\s*b|two step", "two-step"),
        ("reggae", "one-drop"), ("hip ?hop", "hip-hop")):
        if match(r"\b(?:" + pattern + r")\b", text):
            return name
    return None


def timing(step, swing):
    return step / 4 + (swing - .5 if step % 4 == 2 else 0)


def drum_bar(style, measure, final, swing):
    g = STYLES[style]
    notes = []
    def hit(pitch, step, velocity, delay=0):
        notes.append([pitch, measure*4 + timing(step, swing) + delay, .08, velocity])
    for step in g.kicks:
        hit(36, step, 91 if step in (0,8) else 77)
    for step in g.snares:
        hit(37 if g.family == REGGAE else 38, step, 88, .028 if style in ("lo-fi","boom-bap") else 0)
    ghosts = list(g.ghosts)
    if style == "jungle" and measure % 2:
        ghosts = [1, 3, 6, 9, 10, 15]
    if final and style != "dub":
        ghosts.extend([13, 15])
    for step in sorted(set(ghosts) - set(g.snares)):
        hit(38, step, 53 if final and step >= 13 else 33 + (step*7 % 14))
    for step in range(0, 16, 2):
        if style == "dub" and step in (4, 10, 12):
            continue
        strong = step % 4 == (2 if g.family == REGGAE else 0)
        hit(46 if step == 14 and measure % 2 else 42, step, 64 if strong else 42)
    if style in ("jungle", "neurofunk"):
        for step in (1, 7, 9, 13):
            hit(42, step, 30 + step)
    if style == "trap":
        for step in (6 + 2/3, 6 + 4/3, 13, 15, 15.5):
            hit(42, step, 47)
    if g.family == DNB and measure % 2:
        hit(36, 7 if style != "jungle" else 13, 63)
    return notes


def chord_bar(style, measure, tonic, intervals, swing):
    g = STYLES[style]
    root = g.roots[measure % 4]
    rhythm = [(0,1.42),(9,1.05)]
    degrees = (2, 4, 6, 8)
    if g.family == REGGAE:
        rhythm = [(s, .14) for s in (2, 6, 10, 14) if style != "dub" or s in (6, 14)]
        degrees = (0, 2, 4)
    elif g.family == DNB:
        rhythm = [(0, 3.6)] if style == "liquid" else [(6,.32),(14,.21)]
    elif style == "trap":
        rhythm = [(0, 2.75)]
        degrees = (0, 2, 4)
    # Invert into a compact midrange above the bass.
    chord = sorted(55 + (tonic + intervals[(root+d) % 7] - 55) % 12 for d in degrees)
    return [[pitch, measure*4 + timing(step, swing) + i*.009, duration, 49+i*3]
            for step,duration in rhythm for i,pitch in enumerate(chord)]
