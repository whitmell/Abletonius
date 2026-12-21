"""Monophonic pitch detection in overlapping 60 ms frames."""
import itertools
import math
import numpy as np


def pitch(frame, rate, gate):
    x = frame - frame.mean()
    if np.mean(x*x) < gate**2:
        return None
    power = abs(np.fft.rfft(x, 2*len(x)))**2
    ac = np.fft.irfft(power)[:rate//70+2]
    ac /= ac[0]
    peaks = np.where((ac[1:-1] > ac[:-2]) & (ac[1:-1] >= ac[2:]))[0]+1
    peaks = peaks[(peaks >= rate/1000) & (ac[peaks] > .52)]
    if len(peaks):
        lag = peaks[ac[peaks] >= .9*max(ac[peaks])][0]
        return round(69 + 12*math.log2(rate/lag/440))


def transcribe(audio, rate, bpm, bar=4):
    hop = rate//100
    gate = max(.004, float(np.max(abs(audio)))*.045)
    frames = [pitch(audio[i:i+6*hop], rate, gate)
              for i in range(0, len(audio)-6*hop+1, hop)]
    notes = []
    pos = 0
    for key, group in itertools.groupby(frames):
        count = len(list(group))
        if key is not None and count >= 6:
            if not notes:
                origin = pos
            scale = hop*bpm/(rate*60)
            start = round((pos-origin)*scale, 4)
            notes.append([key, start, round(count*scale, 4), 92])
        pos += count
    if not notes:
        raise ValueError("No stable pitch. Try humming closer to the mic.")
    end = notes[-1][1]+notes[-1][2]
    return dict(op="clip", beats=bar*math.ceil(end/bar), notes=notes)
