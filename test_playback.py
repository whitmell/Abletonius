import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from launcher import live_path
from playback import Playback, compare, masking, measure, output
from studio import main
from personalization import Profile


RATE = 24000
T = np.arange(2 * RATE) / RATE


def tone(freq):
    return (.5 * np.sin(2 * np.pi * freq * T)).astype(np.float32)


KICK = tone(80) * (T % .5 < .12)


def sample(x):
    return measure(x[:, None], RATE, "file")


class MeasurementTests(unittest.TestCase):
    def test_stereo_and_frequency(self):
        x = tone(80)
        r = measure(np.stack([x, -x], axis=1), RATE, "stereo")
        self.assertAlmostEqual(r.peak, -6.02, places=2)
        self.assertAlmostEqual(r.rms, -9.03, places=2)
        for band, freq in enumerate([40, 80, 440, 5000]):
            self.assertGreater(sample(tone(freq)).bands[band], 99)
        self.assertIn("500 ms", sample(KICK).report())

    def test_invalid_audio(self):
        for x in (T*0, T*np.nan, T[:15]):
            with self.assertRaises(ValueError):
                sample(x)

    def test_timing_check(self):
        r = sample(KICK)
        self.assertIn("-6.0 dB", compare(r, sample(np.roll(KICK/2, RATE//5))))
        for x in (KICK[:RATE], tone(100) * (T % .3 < .12)):
            with self.assertRaises(ValueError):
                compare(r, sample(x))

    def test_overlap(self):
        kick = sample(KICK)
        self.assertIn("Possible masking", masking(kick, sample(tone(80))))
        for x in (tone(140), np.roll(KICK, RATE//4), tone(80)*.1):
            self.assertIn("Limited evidence", masking(kick, sample(x)))
        with self.assertRaises(ValueError):
            masking(sample(tone(80)), kick)

    def test_reject_microphone(self):
        audio = Mock()
        audio.get_loopback_device_info_generator.return_value = [
            dict(isLoopbackDevice=False, index=1, maxInputChannels=1)]
        with self.assertRaises(ValueError):
            output(audio, 1)


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.session = Playback(self.root)

    def wav(self, name, signal):
        path = self.root / name
        with wave.open(str(path), "wb") as audio:
            audio.setparams((1, 2, RATE, 0, "NONE", ""))
            audio.writeframes((signal*32767).astype("<i2").tobytes())
        return f'"{path}"'

    def test_files_and_feedback(self):
        handle = self.session.handle
        kick = self.wav("kick stem.wav", KICK)
        bass = self.wav("bass.wav", tone(80))
        self.assertIn("Baseline", handle("/analyze " + kick))
        self.assertIn("correlation 1.00", handle("/compare " + kick))
        self.assertIn("cannot isolate", handle("Is the bass masking the kick?"))
        self.assertIn("Possible masking", handle(f"/masking {kick} {bass}"))
        with patch("providers.Ollama.answer", return_value={"answer": "OK"}) as model:
            self.assertIn("OK", handle("How does it sound?"))
            self.assertNotIn(str(self.root), str(model.call_args))
            self.assertIn("Possible masking", str(model.call_args))

    def test_failed_capture(self):
        with patch("playback.record", return_value=(KICK[:,None], RATE, "speaker")) as capture:
            self.session.handle("Analyze the mix.")
            capture.assert_called_once_with(None, 8)
            capture.side_effect = ValueError("No signal")
            with self.assertRaises(ValueError):
                self.session.handle("/analyze")
            self.assertIsNone(self.session.baseline)
            self.assertIsNone(self.session.last)

    def test_live_path(self):
        path = self.root / "Live.exe"
        path.touch()
        with patch.dict("os.environ", ABLETONIUS_LIVE_EXE=str(path)):
            self.assertEqual(live_path(), path.resolve())

    def test_voice_dispatch_without_bridge(self):
        with patch("builtins.input", side_effect=["/listen", "/quit"]), \
                patch("studio.speech", side_effect=["Slash live.", "Slash analyze.", "Stop listening."]), \
                patch("studio.open_live") as launch, patch("studio.live") as bridge, \
                patch("playback.record", return_value=(KICK[:,None], RATE, "speaker")) as capture:
            main(Mock(), Mock(), profile=Profile(None))
        bridge.assert_not_called()
        launch.assert_called_once()
        capture.assert_called_once()
