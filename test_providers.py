import io
import json
import unittest
import wave
from unittest.mock import Mock, patch

import numpy as np

import start
import studio
from providers import Cloud, Ollama, Whisper, validate_plan


class ProviderTests(unittest.TestCase):
    def recorded(self, sections, seconds=60):
        stream = Mock()
        stream.read.side_effect = ((np.full((50, 1), level, dtype=np.float32), False)
                                   for blocks, level in sections for _ in range(blocks))
        with patch("sounddevice.query_devices", return_value={"default_samplerate": 1000}), \
                patch("sounddevice.InputStream") as source, patch("studio.print"):
            source.return_value.__enter__.return_value = stream
            return studio.capture(seconds, voice=True)[0]

    def test_long_command_after_idle_and_mid_sentence_pause(self):
        audio = self.recorded([(280, 0), (320, .1), (40, 0), (50, .2), (50, 0)])
        self.assertEqual(np.count_nonzero(audio), 370 * 50)
        self.assertEqual(len(audio), (10 + 320 + 40 + 50 + 50) * 50)

    def test_limit_discards_partial_recording(self):
        with self.assertRaisesRegex(ValueError, "Nothing sent"):
            self.recorded([(1200, .1)])

    @patch("studio.print")
    @patch("studio.live")
    @patch("studio.speech", side_effect=[
        "Build a 4-bar low-fi hip-hop groove at 85 BPM in D minor. "
        "Create separate tracks for drums, bass, and piano. Use a", "Stop listening."])
    @patch("builtins.input", side_effect=["/listen", "/quit"])
    def test_incomplete_voice_command_never_reaches_live(self, user, speech, live, output):
        studio.main(profile=studio.Profile(None))
        live.assert_not_called()
        self.assertEqual(speech.call_count, 2)
        self.assertFalse(studio.unfinished("Write a song in A."))

    def test_malformed_plans(self):
        for bad in (dict(op="play", bpm=95), dict(op="create", name="Bass"),
                    dict(op="set", device="Delay", param="Mix", percent=101),
                    dict(op="unknown"), dict(op="select", number=True)):
            with self.subTest(action=bad), self.assertRaises(ValueError):
                validate_plan(dict(actions=[dict(op="play"), bad]))

    def test_immediate_transport(self):
        planner = Mock()
        self.assertEqual(studio.plan(planner, "Stop playback.", {}, []), [dict(op="stop")])
        planner.generate.assert_not_called()

    @patch("start.prompt_key")
    @patch("start.main")
    def test_local_default_even_with_cloud_key(self, main, prompt):
        with patch.dict("os.environ", OPENAI_API_KEY="dummy"):
            start.launch([])
        prompt.assert_not_called()
        recognizer, planner = main.call_args.args
        self.assertIsInstance(recognizer, Whisper)
        self.assertIsInstance(planner, Ollama)

    @patch("start.main")
    def test_hybrid(self, main):
        with patch.dict("os.environ", OPENAI_API_KEY="dummy"):
            start.launch(["--planner", "openai"])
        recognizer, planner = main.call_args.args
        self.assertIsInstance(recognizer, Whisper)
        self.assertIsInstance(planner, Cloud)

    @patch("providers.HTTPConnection")
    def test_constrained_loopback(self, http):
        response = http.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"message": {
            "content": '{"actions":[{"op":"stop"}]}'}}).encode()
        self.assertEqual(studio.plan(Ollama(), "Please stop", {}, []), [{"op": "stop"}])
        self.assertEqual(http.call_args.args, ("127.0.0.1", 11434))
        body = json.loads(http.return_value.request.call_args.args[2])
        self.assertIn("actions", body["format"]["properties"])
        self.assertFalse(body["stream"])
        http.return_value.close.assert_called_once()

    @patch("providers.HTTPConnection")
    def test_unavailable_no_cloud_fallback(self, http):
        http.return_value.request.side_effect = ConnectionRefusedError
        with patch.object(Cloud, "generate") as cloud:
            with self.assertRaisesRegex(RuntimeError, "Ollama"):
                studio.plan(Ollama(), "Please stop", {}, [])
            cloud.assert_not_called()

    def test_disallow_remote_model(self):
        with self.assertRaises(ValueError):
            Ollama("example:cloud")

    @patch("studio.capture", return_value=(np.zeros(48000), 48000))
    def test_speech_wav(self, capture):
        recognizer = Mock()
        recognizer.transcribe.return_value = " Stop "
        self.assertEqual(studio.speech(recognizer), "Stop")
        with wave.open(io.BytesIO(recognizer.transcribe.call_args.args[0])) as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()),
                             (1, 2, 48000))

    @patch("studio.print")
    @patch("studio.live")
    @patch("studio.speech", side_effect=[studio.Silence(), "", "Stop listening."])
    @patch("builtins.input", side_effect=["/listen", "/quit"])
    def test_idle_listening(self, user, speech, live, output):
        studio.main(profile=studio.Profile(None))
        self.assertEqual(speech.call_count, 3)
        live.assert_not_called()

    @patch("studio.print")
    @patch("studio.live", side_effect=[dict(target=[0,"Bass"]), ["Abel Bass.adg"],
                                      dict(target=[0,"Bass"]), ["Abel Bass.adg"], "Preview"])
    @patch("studio.speech", side_effect=["Audition nonsense", "Audition able base.", "Stop listening."])
    @patch("builtins.input", side_effect=["/listen", "/quit"])
    def test_listen_after_missing_preset(self, user, speech, live, output):
        studio.main(profile=studio.Profile(None))
        self.assertEqual(speech.call_count, 3)
        self.assertEqual(live.call_args.args[0]["name"], "Abel Bass.adg")

    @patch("studio.print")
    @patch("studio.live", side_effect=[dict(target=[0,"Bass"]), TimeoutError("busy")])
    @patch("studio.speech", side_effect=["Play", "Stop listening."])
    @patch("builtins.input", side_effect=["/listen", "/quit"])
    def test_listen_after_timeout_without_replay(self, user, speech, live, output):
        studio.main(profile=studio.Profile(None))
        self.assertEqual(speech.call_count, 2)
        self.assertEqual(live.call_count, 2)

    @patch("studio.print")
    @patch("studio.time.sleep")
    @patch("studio.speech", side_effect=[RuntimeError("mic"), RuntimeError("mic"), "Stop listening."])
    @patch("builtins.input", side_effect=["/listen", "/quit"])
    def test_capture_backoff(self, user, speech, sleep, output):
        studio.main(profile=studio.Profile(None))
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])
