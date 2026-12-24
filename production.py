"""Estimate production differences from 44.1 kHz stems and calibrated presets."""
import numpy as np


def ambience(stereo, notes, bpm):
    """Look for exponential tails in rests and repeated transients at musical delays."""
    x = stereo[:, :stereo.shape[1]//441*441]
    env = np.sqrt(np.mean(x.reshape(2, -1, 441)**2, axis=(0, 2)))
    if not len(env) or env.max() < 1e-6:
        return {}
    db = 20*np.log10(np.maximum(env/env.max(), 1e-5))
    # Only measure release after all overlapping voices have ended.
    tails = []
    end = 0
    for start, stop in sorted([(round(t*6000/bpm), round((t+d)*6000/bpm))
                               for _, t, d, _ in notes] + [(len(db), len(db))]):
        if end and start-end >= 22:
            y = db[end:min(end+80, start-2)]
            y = y[:next((i for i, v in enumerate(y) if v < -48), len(y))]
            if len(y) >= 18 and y[0] > -32 and y[0]-y[-1] > 8:
                slope, intercept = np.polyfit(np.arange(len(y)), y, 1)
                if slope < -.12 and np.std(y-(intercept+slope*np.arange(len(y)))) < 3:
                    tails.append(-.6/slope)
        end = max(end, stop)
    result = {}
    if len(tails) >= 2:
        result["decay"] = float(np.clip(np.median(tails), .35, 4))

    # Test for a quieter correlated copy followed by another decaying copy.
    # Whitening reduces false matches on sustained fundamentals.
    signal = np.diff(x[np.argmax(x.std(axis=1))].astype(float))
    rises = np.flatnonzero((db[2:]-db[:-2] > 10) & (db[2:] > -18))+2
    attacks = [i*441 for i in rises[np.r_[True, np.diff(rises)>6]]] if len(rises) else []
    best = 0
    for steps in (2, 3, 4, 6, 8):
        lag = round(44100*15*steps/bpm)
        scores = []
        for i in attacks[:60]:
            if i+2*lag+2210 >= len(signal):
                continue
            a = signal[i:i+2205]
            power = a@a
            if power < 1e-9:
                continue
            ratios = []
            for j in (i+lag, i+lag*2):
                b = signal[j-3:j+2208]
                dot = np.max(np.correlate(b, a, "valid"))
                if dot < .45*np.sqrt(power*(b@b)):
                    break
                ratios.append(dot/power)
            if len(ratios) == 2 and .07 < ratios[0] < .55 and .1 < ratios[1]/ratios[0] < .7:
                scores.append(ratios[1]/ratios[0])
        if len(scores) >= 2 and len(scores) > best:
            best = len(scores)
            result.update(steps=steps, feedback=round(np.clip(np.median(scores)*100, 10, 35)))
    return result


def chain(role, target, preset, fallback=None):
    """Return (device, knob percentages, explanation) in signal order.

    Knob conversions measured with the Live 12 Intro Remote Script. The probe
    and the performance differ, so keep corrections small and use dead bands.
    """
    effects = []
    # Early Phase 4.2 probes lack the four-band measurements.
    if preset and "bands" not in preset:
        preset = None
    if preset:
        def bands(x):
            sub, bass, mid, high = x["bands"]
            return np.array([sub+bass, mid, high])

        source, dry = bands(target), bands(preset)
        eq, labels = {}, []
        for i, (band, scale) in enumerate(zip(("Low", "Mid", "High"), (30, 24, 30))):
            # Ignore near-silent bands and avoid EQ chasing a different bass octave.
            if max(source[i], dry[i]) < 4 or role == "Bass" and i == 0:
                continue
            delta = 10*np.log10((source[i]+1)/(dry[i]+1))
            if abs(delta) >= 2:
                db = float(np.clip(delta*.5, -3, 3))
                eq[band+" Gain"] = round(50+100*db/scale, 2)
                labels.append(f"{band} {db:+.1f} dB")
        crest_gap = preset["crest"]-target["crest"]
        # The kit probe plays each pad once at equal velocity. A phrase with
        # softer hats needs a different balance, especially after compression.
        if role == "Drums" and crest_gap > 4 and source[2] >= 20 and "High Gain" not in eq:
            lift = min(2.5, crest_gap*.4)
            eq["High Gain"] = round(50+100*lift/30, 2)
            labels.append(f"High {lift:+.1f} dB")
        if eq:
            effects.append(("Channel EQ", eq, ", ".join(labels)))

        if crest_gap > 4:
            wet = min(60, round(crest_gap*6))
            effects.append(("Compressor", {"Makeup": 0, "Threshold": 40, "Ratio": 50,
                                           "Dry/Wet": wet}, f"-18 dB, 2:1, {wet}% wet"))
        # A deficit of upper partials plus higher transients is weak evidence
        # for soft clipping. Avoid adding distortion based on brightness alone.
        if role != "Drums" and crest_gap > 2 and source[1:].sum()-dry[1:].sum() > 8:
            effects.append(("Saturator", {"Drive": 54, "Output": 92, "Dry/Wet": 18},
                            "+2.9 dB drive, compensated, 18% wet"))

    space = target.get("space", {})
    if "steps" in space:
        steps, feedback = space["steps"], space["feedback"]
        division = {2: 16, 3: 30, 4: 44, 6: 73, 8: 87}[steps]
        effects.append(("Delay", {"Link": 100, "L Sync": 100, "L 16th": division,
                                  "Feedback": round(feedback/.95, 2), "Dry/Wet": 12},
                        f"{steps}/16, {feedback}% feedback, 12% wet"))
    if "decay" in space:
        seconds = space["decay"]
        knob = round(100*np.log(seconds/.2)/np.log(300), 2)
        effects.append(("Reverb", {"Decay Time": float(knob), "Dry/Wet": 12},
                        f"{seconds:.2f} s, 12% wet"))
    elif not preset and fallback and not space:
        name, wet = fallback
        effects.append((name, {"Dry/Wet": wet}, f"{wet}% wet (estimated)"))
    if preset and abs(target["width"]-preset["width"]) > .2:
        if preset["width"] < .05 and role in ("Harmony", "Lead"):
            effects.append(("Chorus-Ensemble", {"Dry/Wet": 10}, "10% wet for mono source"))
        elif preset["width"] >= .05:
            width = int(np.clip(round(100*target["width"]/preset["width"]), 70, 125))
            # Keep the side signal from getting louder as width increases.
            trim = max(0., float(20*np.log10(width/100)))
            params = {"Stereo Width": round(5*width**.5, 2), "Gain": round(50-trim/.7, 2)}
            effects.append(("Utility", params, f"{width}% width, {-trim:.1f} dB"))
    return effects
