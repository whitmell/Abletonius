"""Beat-relative listening features for aligned loops. No model or saved audio."""
import numpy as np

LIMITS = dict(groove=22, harmony=14, tone=14, dynamics=25, balance=15, register=6, stereo=4)


def personalized_score(parts, weights):
    """Preserve the 100-point scale and keep the original breakdown for comparison."""
    total = sum(limit*weights.get(key, 1.) for key, limit in LIMITS.items())
    return 100*sum(value*weights.get(key, 1.) for key, value in parts.items())/total


def _unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-10)


def _db(power):
    return 10*np.log10(np.maximum(power, 1e-5))


def character(samples, rate, beats):
    """Compare like positions in the phrase, independently of playback gain and rate."""
    x = np.asarray(samples, dtype=np.float32)
    x = x / max(float(np.sqrt(np.mean(x*x))), 1e-8)
    # Equal subdivisions keep the features comparable across loopback devices.
    edges = np.rint(np.linspace(0, len(x), 16*beats+1)).astype(int)
    power = (np.add.reduceat(np.mean(x*x, axis=1), edges[:-1]) / np.diff(edges))
    levels = _db(power).clip(-36, 24)
    quarter = _db(power.reshape(-1, 4).mean(axis=1)).clip(-36, 24)
    attack = levels.reshape(-1, 4).max(axis=1)-quarter
    span = float(np.percentile(levels, 90)-np.percentile(levels, 10))

    # Positive changes in low, body and cymbal energy capture offbeats and
    # ghost notes. Blur by one subdivision to tolerate small timing differences.
    size = round(.05*rate)
    windows = np.lib.stride_tricks.sliding_window_view(
        np.pad(x, ((size//2, size//2), (0, 0)), mode="wrap"), size, axis=0)
    freq = np.fft.rfftfreq(size, 1/rate)
    cuts = np.searchsorted(freq, [20, 140, 2400, 8000])
    lanes = []
    window = np.hanning(size)
    for start in range(0, len(edges)-1, 64):
        frames = windows[edges[start:min(start+64, len(edges)-1)]]
        spectrum = (abs(np.fft.rfft(frames*window))**2).mean(axis=1)
        lanes.append(np.stack([spectrum[:, a:b].sum(axis=1) for a, b in zip(cuts, cuts[1:])]))
    bands = np.concatenate(lanes, axis=1)
    envelope = np.sqrt(bands)
    rises = np.maximum(0, envelope-np.roll(envelope, 1, axis=1))
    groove = _unit(2*rises+np.roll(rises, 1, axis=1)+np.roll(rises, -1, axis=1))
    groove[bands.mean(axis=1) < bands.mean()*1e-5] = 0

    # Half-beat spectra retain changes in note order and instrument texture.
    # Average channel powers so wide stereo sounds do not cancel in mono.
    size = min(len(x), round(rate*.2))
    frames = np.lib.stride_tricks.sliding_window_view(
        np.pad(x, ((size//2, size//2), (0, 0)), mode="wrap"), size, axis=0)
    freq = np.fft.rfftfreq(size, 1/rate)
    cuts = np.searchsorted(freq, np.geomspace(30, 8000, 25))
    bins = np.flatnonzero((freq >= 80) & (freq < 2000))
    pitch = 69+12*np.log2(freq[bins]/440)
    weights = np.maximum(0, 1-abs((pitch[:, None]-np.arange(12)+6) % 12-6))
    colors, chroma = [], []
    window = np.hanning(size)
    for start in range(0, 2*beats, 16):
        chunk = frames[edges[4::8][start:start+16]]
        spectrum = (abs(np.fft.rfft(chunk*window))**2).mean(axis=1)
        colors.extend(np.stack([spectrum[:, a:b].sum(axis=1) for a, b in zip(cuts, cuts[1:])], axis=1))
        chroma.extend(np.sqrt(spectrum[:, bins]) @ weights)
    color = _unit(np.asarray(colors)**.3)
    pitches = _unit(np.asarray(chroma))
    return dict(groove=groove.tolist(), contour=quarter.tolist(), attack=attack.tolist(),
                span=span, color=color.tolist(), pitches=pitches.tolist())


def _distance(a, b):
    # Mean cosine distance, excluding jointly silent frames.
    a, b = np.asarray(a), np.asarray(b)
    active = np.any(a, axis=1) | np.any(b, axis=1)
    return float(np.mean(np.clip(1-(a*b).sum(axis=1)[active], 0, 1))) if active.any() else 0.


def score_parts(reference, observed, band_error, pitch, width, crest):
    """Weighted error contributions, summing to at most 100. Lower is closer."""
    def deviation(key, scale):
        diff = np.asarray(reference[key])-observed[key]
        return float(np.mean(np.minimum(1, abs(diff)/scale)))

    return dict(
        groove=LIMITS["groove"]*_distance(reference["groove"], observed["groove"]),
        harmony=LIMITS["harmony"]*_distance(reference["pitches"], observed["pitches"]),
        tone=LIMITS["tone"]*_distance(reference["color"], observed["color"]),
        dynamics=(10*deviation("contour", 10) + 5*deviation("attack", 4)
                  + 5*deviation("span", 12) + 5*min(1, abs(crest)/12)),
        balance=LIMITS["balance"]*min(1, band_error/60),
        register=LIMITS["register"]*min(1, abs(pitch)/12),
        stereo=LIMITS["stereo"]*min(1, abs(width)))
