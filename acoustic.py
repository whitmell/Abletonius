"""Measure loaded Live presets through a local loopback and match their acoustic features."""
import json
import os
from pathlib import Path
import re
import time
import uuid
from functools import lru_cache

import numpy as np

from Abletonius import ROOT, name_key, publish
from playback import record, measure

INDEX = ROOT / "acoustic-index-v1.json"
STARTERS = {
    "Drums": ["Dry Session Kit", "808 Core Kit", "Boom Bap Kit", "909 Core Kit"],
    "Bass": ["Sub Sub Bass", "Abel Bass", "Electric Bass Raw", "Basic Reese Bass"],
    "Harmony": ["E-Piano Basic", "Grand Piano", "Basic Pluck Keys", "Basic Mellow Pad"],
    "Lead": ["Basic Retro Lead", "Basic Glide Lead"],
}
PADS = (36, 38, 42, 46)


def database(path=INDEX):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}


def describe(samples, rate):
    reading = measure(samples, rate, "file")
    x = samples.astype(np.float32)
    n = round(rate*.1)
    frames = x[:len(x)//n*n].reshape(-1, n, x.shape[1])
    power = np.abs(np.fft.rfft(frames*np.hanning(n)[None, :, None], axis=1))**2
    mean = power.mean(axis=(0, 2))
    bands = np.add.reduceat(mean, [2, 5, 9, 16, 30, 60, 120, 250, 500, 750])
    width = (x[:, 0]-x[:, -1]).std()/max(x.std(), .00001)
    return dict(spectrum=(bands/bands.sum()).tolist(), bands=reading.bands.tolist(), width=float(width),
                crest=float(reading.peak-reading.rms), rms=float(reading.rms),
                peak=float(reading.peak), active=float(20*np.log10(max(
                    .000001, np.percentile(reading.envelope, 90)))))


def probe_notes(role, bpm, preset):
    # Positions in seconds, independent of the project tempo.
    pitches = {"Drums": PADS, "Bass": (33, 36, 40, 33),
               "Harmony": (60, 64, 67, 72), "Lead": (69, 72, 76, 69)}[role]
    shift = 12 if name_key(preset) == name_key("Sub Sub Bass") else 0
    scale = bpm/60
    return dict(notes=[[p+shift, (.12+i*.5)*scale, (.12 if role == "Drums" else .37)*scale, 88]
                       for i, p in enumerate(pitches)], beats=2.65*scale, verify_drums=role == "Drums")


def analyze_probe(samples, rate, role):
    # Locate the first strike rather than assuming a particular audio-driver latency.
    energy = np.max(abs(samples), axis=1)
    if energy.max() < .0005:
        raise ValueError("Silent calibration. Check /output and Live routing.")
    if energy.max() >= .999:
        raise ValueError("Clipped calibration. Try a lower probe velocity.")
    first = int(np.flatnonzero(energy > energy.max()*.04)[0])
    section = samples[first:first+2*rate]
    if len(section) < 1.95*rate:
        raise ValueError("Late start. Check Live launch quantization.")
    data = describe(section, rate)
    if role == "Drums":
        levels = {}
        for i, key in enumerate(PADS):
            hit = section[round(i*.5*rate):round((i*.5+.18)*rate)]
            levels[str(key)] = float(20*np.log10(max(.000001, np.sqrt(np.mean(hit**2)))))
        if min(levels.values()) < max(levels.values())-38:
            raise ValueError(f"Quiet or missing pad response {levels}")
        data["hits"] = levels
    return data


def calibrate(live, preset, role, selected, *, allow_partial=False, sustained=False):
    token = uuid.uuid4().hex
    target = live(dict(op="probe_start", token=token))
    try:
        # Large multisample racks can block Live's display tick for several seconds.
        # Keep polling the same request rather than issuing a second load.
        live(dict(op="instrument", target=target, name=preset), timeout=45)
        until = time.monotonic()+12
        while True:
            state = live(dict(op="state"))
            if state["target"][0] != target[0]:
                raise ValueError("Selection changed.")
            if state["instrument"]:
                break
            if time.monotonic() > until:
                raise ValueError("Instrument did not load.")
            time.sleep(.1)
        pads = live(dict(op="pads", target=state["target"]))
        if allow_partial and pads:
            role = "Drums"
        partial = role == "Drums" and not all(str(k) in pads for k in PADS)
        if partial and not allow_partial:
            raise ValueError(f"Missing verified drum pads. Found {pads}")
        if role != "Drums" and pads:
            raise ValueError("Assign a drum rack to Drums.")
        probe = probe_notes(role, state["bpm"], preset)
        if sustained:
            scale = state["bpm"]/60
            probe = dict(notes=[[probe["notes"][0][0], .12*scale, 4.8*scale, 88]], beats=6.2*scale)
        if partial:
            probe["verify_drums"] = False
            # Untagged percussion racks often use the common C1 range.
            # Impulse presets instead play on the white keys starting at C3.
            keys = (60, 62, 64, 65) if impulse_preset(preset) else PADS
            for note, fallback in zip(probe["notes"], keys):
                note[0] = pads.get(str(note[0]), fallback)
        time.sleep(.25)
        samples, rate, device = record(selected, 7 if sustained else 4, trigger=lambda: live(
            dict(op="probe_fire", token=token, **probe)))
        data = analyze_probe(samples, rate, "Percussion" if partial else role)
        if sustained:
            data["probe"] = "sustained"
        return dict(data, name=preset, role=role, device=device, pads=pads)
    finally:
        live(dict(op="probe_end", token=token))


def unique_key(name, items):
    key = name_key(name)
    if key in items and items[key]["name"] != name:
        return key + ":" + name
    return key


def index_status(path=INDEX):
    report = path.with_name("acoustic-progress.json")
    items = database(path)
    if not report.exists():
        return f"{len(items)} measured presets. No full scan yet."
    data = json.loads(report.read_text(encoding="utf8"))
    total = data["total"]-len(data["empty"])
    status = data["status"]
    if status not in ("finished", "interrupted") and time.time()-data["updated"] > 90:
        status = "no recent update, last preset " + status
    return (f"{data['measured']}/{total} measured in last full scan | "
            f"{len(data['errors'])} failed | {len(data['empty'])} empty devices | {status}")


def impulse_preset(preset):
    # Some Impulse instruments are packaged as .adg racks with effects.
    root = Path(os.getenv("ProgramData", r"C:\ProgramData")) / "Ableton"
    return preset.lower().endswith(".adv") or any(
        (folder/preset).is_file() for folder in root.glob("Live 12*/Resources/Core Library/Devices/Instruments/Impulse"))


def instrument_roles(names):
    """Use the installed library's categories before guessing from a display name."""
    root = Path(os.getenv("ProgramData", r"C:\ProgramData")) / "Ableton"
    wanted = set(names)
    folders = {}
    for library in root.glob("Live 12*/Resources/Core Library"):
        for sub in ("Racks", "Devices/Instruments"):
            for file in (library/sub).rglob("*"):
                if file.name in wanted and file.is_file():
                    folders[file.name] = set(file.parent.relative_to(library).parts)
    for name in names:
        folder = folders.get(name, set())
        if folder & {"Drum Racks", "Impulse"}:
            role = "Drums"
        elif "Bass" in folder:
            role = "Bass"
        elif "Synth Lead" in folder or name == "Drift":
            role = "Lead"
        elif folder:
            role = "Harmony"
        else:
            role = next((role for role, word in (("Drums", "kit"), ("Lead", "lead"), ("Bass", "bass"))
                         if re.search(r"\b"+word+r"\b", name, re.I)), "Harmony")
        yield role, name


EMPTY_DEVICES = {"Drum Rack", "Instrument Rack", "Drum Sampler", "Simpler", "Impulse", "External Instrument"}


def index_all(live, names, selected, path=INDEX):
    items = database(path)
    indexed = {v["name"] for v in items.values()}
    jobs = list(instrument_roles([n for n in names if n not in indexed and n not in EMPTY_DEVICES]))
    report = path.with_name("acoustic-progress.json")
    failures = {}
    def checkpoint(status):
        publish(report, dict(status=status, total=len(names), measured=len(indexed.intersection(names)),
                             empty=sorted(EMPTY_DEVICES.intersection(names)), errors=failures,
                             updated=time.time()))
    checkpoint("starting")
    consecutive = 0
    try:
        for i, (role, preset) in enumerate(jobs, 1):
            print(f"[{i}/{len(jobs)}] {role} | {preset}", flush=True)
            checkpoint(preset)
            try:
                try:
                    data = calibrate(live, preset, role, selected, allow_partial=True)
                except ValueError as exc:
                    if role == "Drums" or not str(exc).startswith(("Silent calibration", "Late start")):
                        raise
                    print("Retrying with a held note for a slow attack.", flush=True)
                    data = calibrate(live, preset, role, selected, allow_partial=True, sustained=True)
            except (ValueError, OSError) as exc:
                failures[preset] = str(exc)
                print("Skipped:", exc, flush=True)
                consecutive += 1
                if consecutive >= 4 or any(s in str(exc) for s in
                        ("blank set", "Selection changed", "Calibration", "No readable Live reply")):
                    raise
                continue
            items[unique_key(preset, items)] = data
            publish(path, items)
            indexed.add(preset)
            consecutive = 0
    except BaseException:
        checkpoint("interrupted")
        raise
    checkpoint("finished")
    print(f"Measured {len(indexed.intersection(names))} sounds. {len(failures)} failures. See {report}")


def index_sounds(live, names, selected, args="", path=INDEX):
    report = path.with_name("acoustic-progress.json")
    if report.exists():
        data = json.loads(report.read_text(encoding="utf8"))
        if data["status"] not in ("finished", "interrupted") and time.time()-data["updated"] < 90:
            raise ValueError("A calibration scan is already active. Use /indexstatus.")
    if not live(dict(op="state")).get("acoustic_version"):
        raise ValueError("Restart Live with the Phase 4.2 Remote Script.")
    if args.casefold() == "all":
        return index_all(live, names, selected, path)
    choices = {name_key(n): n for n in names if n.lower().endswith((".adg", ".adv"))}
    items = database(path)
    if args:
        kind, _, query = args.partition(" ")
        kind = kind.title()
        if kind in STARTERS and query == "*":
            words = {"Drums": ("kit",), "Bass": ("bass",), "Lead": ("lead",),
                     "Harmony": ("keys", "pad", "piano", "strings", "guitar")}[kind]
            work = [(kind, name) for key, name in choices.items()
                    if key not in items and any(w in key for w in words)]
            print(f"{len(work)} additional {kind} candidates. Ctrl+C stops after saving completed presets.")
        elif kind in STARTERS and query in names and query.lower().endswith((".adg", ".adv")):
            work = [(kind, query)]
        elif kind not in STARTERS or name_key(query) not in choices:
            raise ValueError("Use /indexsounds or /indexsounds Drums 808 Core Kit (Drums, Bass, Harmony, Lead).")
        else:
            work = [(kind, choices[name_key(query)])]
    else:
        work = [(role, choices[name_key(p)]) for role, presets in STARTERS.items() for p in presets
                if name_key(p) in choices and name_key(p) not in items]
    for role, preset in work:
        print(f"Auditioning {role} | {preset}", flush=True)
        data = calibrate(live, preset, role, selected)
        items[unique_key(preset, items)] = data
        path.parent.mkdir(exist_ok=True, parents=True)
        publish(path, items)
        print(f"Saved {data['rms']:.1f} dBFS", data["pads"] or "", flush=True)
    print(f"{len(items)} measured instruments in {path}")


@lru_cache(maxsize=1)
def categories():
    """Preserve all indexed sounds, but separate pitched instruments from effects racks."""
    root = Path(os.getenv("ProgramData", r"C:\ProgramData")) / "Ableton"
    result = {}
    for library in root.glob("Live 12*/Resources/Core Library"):
        for sub in ("Racks/Instrument Racks", "Devices/Instruments"):
            for file in (library/sub).rglob("*"):
                if file.suffix.lower() in (".adg", ".adv"):
                    result[file.name] = file.parent.name.removesuffix(" MPE")
    return result


def distance(target, entry):
    """Compare distribution shape independently of recorded level."""
    spectral = np.linalg.norm(np.sqrt(target["spectrum"])-np.sqrt(entry["spectrum"]))
    score = spectral + .14*abs(target["width"]-entry["width"]) + .012*abs(target["crest"]-entry["crest"])
    if entry.get("role") == "Harmony" and target.get("short_articulation"):
        # A slow swell or built-in rhythm changes the apparent timing of short notes.
        family = categories().get(entry["name"])
        if family in ("Pad", "Evolving", "Synth Rhythmic") or entry.get("probe") == "sustained":
            score += .22
        if family in ("Synth Keys", "Piano & Keys", "Plucked", "Mallets"):
            score -= .06
        if "active" in entry:
            score += .02*abs(target["active"]-target["rms"]-entry["active"]+entry["rms"])
    return float(score)


def ranked(role, features, entries, available=None):
    candidates = [entry for key, entry in entries.items() if entry["role"] == role
                  and (role != "Harmony" or categories().get(entry["name"]) != "Effects")
                  and (available is None or name_key(entry["name"]) in available)
                  and (role != "Drums" or (entry.get("hits") and all(str(p) in entry["pads"] for p in PADS)))]
    return sorted(candidates, key=lambda entry: distance(features, entry))


def drum_balance(stereo, notes, bpm):
    # Estimate relative energy at each detected hit, using appropriate
    # frequency bands to reduce bleed from simultaneous instruments.
    result = {}
    for key, lo, hi in [(36, 30, 160), (38, 160, 5500), (42, 5500, 17000), (46, 5500, 17000)]:
        levels = []
        for pitch, beat, _, velocity in notes:
            if pitch != key or (key == 38 and velocity < 60):
                continue
            pos = round(beat*60/bpm*44100)
            segment = stereo[:, pos:pos+4410]
            if segment.shape[1] < 2205:
                continue
            power = abs(np.fft.rfft(segment, 4410))**2
            energy = power[:, lo//10:hi//10].sum()
            levels.append(float(10*np.log10(max(1e-10, energy))))
        if levels:
            result[str(key)] = float(np.median(levels))
    return result


def balance_hits(notes, target, entry):
    source, kit = target.get("hits", {}), entry.get("hits", {})
    if "36" not in source or not kit:
        return
    for note in notes:
        key = str(note[0])
        if key not in source:
            continue
        # Relative to an 88-velocity kick. Limit corrections and preserve accents.
        delta = (source[key]-source["36"])-(kit[key]-kit["36"])
        nominal = {"36": 95, "38": 86, "42": 53, "46": 53}[key]
        factor = np.clip(95/nominal*10**(delta/30), .78, 1.85)
        note[3] = int(np.clip(round(note[3]*factor), 1, 120))


def gains(parts, features, selected, seconds):
    """Estimate phrase RMS from standardized probes. Never boost above unity."""
    offsets, peaks = {}, {}
    for (role, _, _), notes in parts:
        target = features[role]
        item = selected.get(role)
        if item is None:
            # Conservative nominal levels until the local instrument is measured.
            rms, peak = -20., -5.
        else:
            # Probes ran with a -12 dB track fader. Scale for note density and velocity.
            density = sum((v/88)**3 for _, _, _, v in notes)/max(1, seconds*2)
            if role != "Drums":
                beats = target["beats"]
                density = sum((v/88)**3 * d for _, _, d, v in notes)/(.74*beats)
            correction = float(np.clip(10*np.log10(max(.05, density)), -8, 9))
            rms = item["rms"]+12+correction
            peak = item["peak"]+12+max(0, correction*.5)
        offsets[role] = target["rms"]-rms
        peaks[role] = peak
    # One shared trim preserves relative target levels and leaves mix headroom.
    peak_sum = 10*np.log10(sum(10**((peaks[k]+v)/10) for k, v in offsets.items()))
    trim = max(max(offsets.values()), peak_sum+4)
    return {role: round(float(np.clip(value-trim, -42, 0)), 1) for role, value in offsets.items()}


def match(parts, features, entries, seconds, available=None):
    chosen, result = {}, []
    for (role, presets, fx), notes in parts:
        options = ranked(role, features[role], entries, available)
        midi = [n.copy() for n in notes]
        if options:
            chosen[role] = options[0]
            presets = [entry["name"] for entry in options] + presets
            if role == "Drums":
                balance_hits(midi, features[role], options[0])
        result.append(((role, presets, fx), midi))
    return result, gains(result, features, chosen, seconds), chosen
