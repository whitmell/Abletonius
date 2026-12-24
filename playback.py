"""Bounded playback-only capture and offline analysis. Never open a microphone."""
from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import threading

import numpy as np


def endpoints(audio):
    return {d["index"]: d for d in audio.get_loopback_device_info_generator()
            if d["isLoopbackDevice"] and d["maxInputChannels"] in (1, 2)}


def output(audio, index):
    if isinstance(index, str):
        matches = [d for d in endpoints(audio).values() if index.casefold() in d["name"].casefold()]
        if len(matches) != 1:
            raise ValueError("Playback output missing or ambiguous. Check /outputs and select with /output NUMBER.")
        return matches[0]
    if index is None:
        index = audio.get_default_wasapi_loopback()["index"]
    device = endpoints(audio).get(index)
    if not device:
        raise ValueError("Choose a mono or stereo playback output with /outputs then /output NUMBER.")
    return device


def record(index, seconds, *, trigger=None):
    import pyaudiowpatch as pa
    with pa.PyAudio() as audio:
        device = output(audio, index)
        rate, channels = int(device["defaultSampleRate"]), device["maxInputChannels"]
        name = device["name"]
        print(f"Measuring {seconds}s of all Windows audio on {name}", flush=True)
        samples = np.empty((seconds * rate, channels), np.float32)
        done = threading.Event()
        count = 0
        errors = []

        def receive(data, frames, timing, status):
            nonlocal count
            if status:
                errors.append(status)
            n = min(frames, len(samples) - count)
            samples[count:count+n] = np.frombuffer(data, np.float32, n * channels).reshape(n, channels)
            count += n
            if count == len(samples):
                done.set()
                return None, pa.paComplete
            return None, pa.paContinue

        stream = audio.open(format=pa.paFloat32, channels=channels, rate=rate, input=True,
                            input_device_index=device["index"], stream_callback=receive,
                            frames_per_buffer=1024)
        try:
            if trigger:
                trigger()
            if not done.wait(seconds + 1.5) or errors:
                raise ValueError("Incomplete playback. Check /outputs, play a continuous loop or use a WAV export.")
        finally:
            stream.close()
    return samples, rate, name


def read_file(path, max_seconds=30):
    import av
    path = Path(path.strip('"'))
    if not path.is_file() or path.suffix.lower() not in (".wav", ".aif", ".aiff", ".flac"):
        raise ValueError("Use a local WAV, AIFF or FLAC file.")
    chunks = []
    with path.open("rb") as source, av.open(source, format={".wav": "wav", ".flac": "flac"}.get(
            path.suffix.lower(), "aiff")) as container:
        stream = container.streams.audio[0]
        rate = stream.rate
        if not 16000 <= rate <= 192000 or stream.channels not in (1, 2):
            raise ValueError("Use mono or stereo audio at 16–192 kHz.")
        converter = av.AudioResampler(format="fltp", layout=stream.layout, rate=rate)
        length = 0
        for frame in container.decode(stream):
            length += frame.samples
            if length > rate * max_seconds:
                raise ValueError(f"Export up to {max_seconds} seconds of the passage.")
            chunks.extend(f.to_ndarray().T for f in converter.resample(frame))
    if not chunks:
        raise ValueError("Empty audio file.")
    return np.concatenate(chunks), rate, "file"


def db(value):
    return 20 * np.log10(np.maximum(1e-8, value))


@dataclass
class Reading:
    source: str
    duration: float
    peak: float
    rms: float
    bands: np.ndarray
    envelope: np.ndarray
    low: np.ndarray

    def report(self):
        warning = " Near full scale. Check Live's meters for clipping." if self.peak >= -0.1 else ""
        sub, bass, mid, high = self.bands
        rises = np.flatnonzero((np.diff(db(self.envelope)) > 5) &
                               (self.envelope[1:] > self.envelope.max() * .1)) + 1
        attacks = []
        for i in rises:
            if not attacks or i - attacks[-1] >= 4:
                attacks.append(i)
        timing = (f" Median gap {np.median(np.diff(attacks))*20:.0f} ms." if len(attacks) >= 3 else "")
        return (f"{self.duration:g}s | Sample peak {self.peak:.1f} dBFS | RMS {self.rms:.1f} dBFS | "
                f"Crest {self.peak-self.rms:.1f} dB.{warning}\n"
                f"Energy share | Sub 20–60 Hz {sub:.1f}% | Bass 60–250 Hz {bass:.1f}% | "
                f"Mids 250 Hz–2 kHz {mid:.1f}% | Highs above 2 kHz {high:.1f}%\n"
                f"{len(attacks)} sharp level rises on a 20 ms grid.{timing}")


def measure(samples, rate, source):
    """Average channel power, so opposite-polarity stereo won't cancel."""
    hop = round(rate * .02)
    if len(samples) < rate // 2 or not np.isfinite(samples).all():
        raise ValueError("Use at least half a second of valid audio.")
    peak = np.abs(samples).max()
    if peak < .0001:
        raise ValueError("No usable playback. Check /outputs and Live routing, or use a WAV export.")
    blocks = samples[:len(samples)//hop*hop].reshape(-1, hop, samples.shape[1])
    envelope = np.sqrt(np.mean(blocks**2, axis=(1, 2)))
    # 100 ms Hann windows give 10 Hz spacing. Batch to limit peak memory.
    window = np.hanning(5 * hop).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(samples, len(window), axis=0)[::hop]
    bands = np.zeros(4)
    low = []
    for start in range(0, len(frames), 32):
        power = (np.abs(np.fft.rfft(frames[start:start+32] * window))**2).mean(axis=1)
        bands += np.add.reduceat(power.sum(axis=0), [2, 6, 25, 200])
        low.append(power[:, 3:16])
    if bands.sum() < 1e-12 or envelope.max() < .00001:
        raise ValueError("No measurable audio above 20 Hz.")
    return Reading(source, len(samples)/rate, db(peak), db(np.sqrt(np.mean(samples**2))),
                   bands * 100 / bands.sum(), envelope,
                   np.concatenate(low) * (2 / (len(window) * np.sum(window**2))))


def compare(before, after):
    if before.source != after.source or abs(before.duration - after.duration) > .001:
        raise ValueError("Use the same output and passage length as /analyze.")
    a, b = before.envelope, after.envelope
    a, b = a-a.mean(), b-b.mean()
    norm = np.linalg.norm(a) * np.linalg.norm(b)
    if len(a) != len(b) or norm < 1e-9:
        raise ValueError("Cannot match timing. Use the same rhythmic passage.")
    # Allow a different starting point within a repeating loop.
    corr = np.fft.irfft(np.fft.rfft(a) * np.fft.rfft(b).conj(), n=len(a)) / norm
    if corr.max() < .75:
        raise ValueError("Timing differs too much. Replay the same loop or export matching ranges.")
    return (f"Against baseline | Envelope correlation {corr.max():.2f} | "
            f"Peak {after.peak-before.peak:+.1f} dB | RMS {after.rms-before.rms:+.1f} dB | "
            f"20–250 Hz energy share {sum(after.bands[:2]-before.bands[:2]):+.1f} percentage points.\n"
            "Timing similarity cannot confirm identical material. Level-match before judging the change.")


def masking(kick, bass):
    if abs(kick.duration - bass.duration) > .001 or kick.low.shape != bass.low.shape:
        raise ValueError("Export both stems from the same start and end at the same sample rate.")
    k, b = kick.low, bass.low
    ke = k.sum(axis=1)
    if min(ke.max(), b.sum(axis=1).max()) < 1e-8:
        raise ValueError("Insufficient low-frequency content in one or both stems.")
    active = ke >= ke.max() * .1
    if active.mean() > .9:
        raise ValueError("Cannot identify separate kick hits. Use an isolated kick stem.")
    # Weight each bin by kick power. Bass within 6 dB of kick power is a candidate.
    overlap = k[active] * (b[active] >= k[active] * .25)
    fraction = overlap.sum() / k[active].sum()
    result = (f"Assuming aligned isolated stems, bass overlaps {fraction:.0%} of kick energy "
              "in 30–150 Hz during strong kick frames (bass within 6 dB or louder). ")
    if fraction < .3:
        return result + "Limited evidence of low-end competition. Check by ear before changing levels."
    freq = (3 + overlap.sum(axis=0).argmax()) * 10
    return result + (f"Possible masking near {freq} Hz. Try lowering bass by 2 dB during kicks, "
                     "then bypass the change and compare. Overlap alone cannot prove masking.")


def audio_command(text):
    phrase = text.casefold().strip().rstrip(".?!")
    if re.fullmatch(r"(?:analy[sz]e|measure|listen to) (?:the |my |this )?(?:mix|playback|loop)", phrase):
        return "/analyze"
    if phrase in ("compare playback", "compare the mix", "compare to baseline", "compare the loop"):
        return "/compare"
    if re.fullmatch(r"is (?:the |my )?bass masking (?:the |my )?kick", phrase):
        return "/masking"
    if phrase in ("how does it sound", "how does the mix sound", "give me mix feedback"):
        return "/feedback"
    return text


class Playback:
    def __init__(self, root, preference="playback-output.txt"):
        self.preference = root / preference
        self.baseline = self.stems = self.last = None

    def selected(self):
        if self.preference.exists():
            return self.preference.read_text(encoding="utf8").strip() or None
        return None

    def devices(self, key, arg):
        import pyaudiowpatch as pa
        with pa.PyAudio() as audio:
            if key == "/outputs":
                selected = self.selected()
                if not selected:
                    selected = "Windows default — " + audio.get_default_wasapi_loopback()["name"]
                return "\n".join(f"{i} {d['name']}" for i, d in endpoints(audio).items()) + (
                    "\nSelected: " + selected)
            if not arg:
                raise ValueError("Use /output NUMBER or /output default.")
            choice = None if arg.casefold() == "default" else int(arg) if arg.isdecimal() else arg
            name = output(audio, choice)["name"]
            self.preference.parent.mkdir(parents=True, exist_ok=True)
            self.preference.write_text(name if choice is not None else "", encoding="utf8")
            self.baseline = self.last = None
            return f"Using {name}."

    def handle(self, text):
        key, _, arg = audio_command(text).partition(" ")
        arg = arg.strip()
        if key in ("/outputs", "/output"):
            return self.devices(key, arg)
        if key in ("/analyze", "/analyse", "/compare"):
            comparing = key == "/compare"
            if comparing and self.baseline is None:
                raise ValueError("Measure the original with /analyze first.")
            self.last = None
            if not comparing:
                self.baseline = None
            if not arg or re.fullmatch(r"\d+(?: seconds?)?", arg):
                seconds = int(arg.split()[0]) if arg else (
                    round(self.baseline.duration) if comparing and self.baseline.source != "file" else 8)
                if not 1 <= seconds <= 30:
                    raise ValueError("Choose 1–30 seconds.")
                if comparing and self.baseline.source == "file":
                    raise ValueError("Use /compare with the matching exported file.")
                reading = measure(*record(self.selected(), seconds))
            else:
                reading = measure(*read_file(arg))
            report = reading.report()
            if comparing:
                report += "\n" + compare(self.baseline, reading)
            else:
                self.baseline = reading
            self.last = report
            return report + ("" if comparing else "\nBaseline ready for /compare.")
        if key == "/masking":
            if arg:
                self.last = self.stems = None
                paths = shlex.split(arg, posix=False)
                if len(paths) != 2:
                    raise ValueError('Use /masking "kick.wav" "bass.wav" with aligned isolated stems.')
                self.stems = masking(*(measure(*read_file(path)) for path in paths))
            if not self.stems:
                return ('I cannot isolate kick and bass from a mix. Export aligned solo stems and use '
                        '/masking "kick.wav" "bass.wav".')
            self.last = self.stems
            return "Last supplied kick and bass stems | " + self.stems
        if key == "/feedback":
            if not self.last:
                return "Play the passage and run /analyze first, or supply stems with /masking."
            from providers import Ollama
            prompt = ("Give two sentences on the supplied measurements. First describe a measured fact "
                      "using the supplied band names. Refer to 'the signal'. Unless the user supplies "
                      "the source, you do not know whether it is a solo instrument, a mix, or unrelated "
                      "audio. For an unknown source suggest checking it in context, without recommending "
                      "gain or EQ changes. Do not judge balance or infer missing content from peak, RMS "
                      "or energy distribution alone. Distinguish evidence "
                      "from hypotheses. Never claim to hear audio, isolate sources from a mix, measure LUFS "
                      "or prove clipping or masking. Suggest one reversible listening test. No actions. "
                      "Return JSON with answer text and an empty sources array.")
            result = Ollama().answer([dict(role="system", content=prompt),
                                      dict(role="user", content=self.last + "\n" + arg)])
            return "Local model suggestion on last measurement | " + result["answer"]
        return None
