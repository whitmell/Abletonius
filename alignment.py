"""Compare reference and playback across sample rates and capture latencies."""
import numpy as np
from playback import measure


def accents(samples, rate):
    """Low, mid and high onset strengths at 10 ms intervals."""
    size = round(.05*rate)
    windows = np.lib.stride_tricks.sliding_window_view(samples.mean(axis=1), size)[::round(.01*rate)]
    bands = []
    for start in range(0, len(windows), 128):
        power = abs(np.fft.rfft(windows[start:start+128]*np.hanning(size)))**2
        bands.extend(np.sqrt(np.add.reduceat(power, [1, 7, 120], axis=1)))
    rises = np.maximum(0, np.diff(bands, axis=0))
    strengths = np.array([np.convolve(row, [1, 2, 3, 2, 1], mode="same") for row in rises.T])
    # The same drum figure repeats each bar. Disambiguate using bass movement
    # modulo octaves, so the first render's register error doesn't shift the loop.
    size = round(.2*rate)
    frames = np.lib.stride_tricks.sliding_window_view(samples.mean(axis=1), size)[::rate//20]
    peaks = []
    for start in range(0, len(frames), 32):
        spectrum = abs(np.fft.rfft(frames[start:start+32]*np.hanning(size), n=rate))
        peaks.extend(20+spectrum[:, 20:126].argmax(axis=1))
    pitch = np.interp(np.arange(strengths.shape[1]), 5*np.arange(len(peaks))+10,
                      2*np.pi*np.log2(peaks))
    return np.vstack([strengths, np.cos(pitch), np.sin(pitch)])


def align(pattern, samples, rate, seconds, max_lag=None):
    """Search for a compatible eight-bar window, favoring early repeats."""
    length = round(seconds*rate)
    if len(samples) < length:
        raise ValueError("Playback is shorter than the reference loop.")
    count = 1+int((len(samples)-length)*100/rate)
    if max_lag is not None:
        count = min(count, 1+round(max_lag*100))
    scores = np.zeros(count)
    for weight, ref, observed in zip((.15, .15, .15, .275, .275), pattern, accents(samples, rate)):
        n = min(len(ref), len(observed)-count+1)
        ref = ref[:n]
        center = ref-ref.mean()
        cross = np.correlate(observed, center, "valid")[:count]
        total = np.cumsum(np.r_[0., observed])
        total2 = np.cumsum(np.r_[0., observed**2])
        var = (total2[n:]-total2[:-n])-(total[n:]-total[:-n])**2/n
        scores += weight*cross/np.maximum(1e-12, np.linalg.norm(center)*np.sqrt(var[:count].clip(0)))
    if scores.max() < .12:
        raise ValueError("No matching rhythmic passage found.")
    i = int(np.flatnonzero(scores >= scores.max()-.015)[0])
    offset = round(i*rate/100)

    return samples[offset:offset+length], i/100, float(scores[i])


def profile(samples, rate):
    """Level-independent mix statistics, not a perceptual similarity score."""
    audio = samples.mean(axis=1)
    frames = np.lib.stride_tricks.sliding_window_view(audio, rate//5)[::rate//20]
    window = np.hanning(frames.shape[1])
    peaks = []
    for pos in range(0, len(frames), 32):
        spectrum = np.abs(np.fft.rfft(frames[pos:pos+32]*window, n=rate))[:, 20:126]
        peaks.extend(spectrum.argmax(axis=1)+20)
    return np.median(peaks), measure(samples, rate, "file").bands
