import http.client
import io
import json
import threading
import unittest
import wave
from unittest.mock import Mock, patch

from personalization import Profile
from web_ui import Handler, Session, ThreadingHTTPServer


class WebTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.recognizer = Mock()
        self.recognizer.transcribe.return_value = "Slash tracks."
        self.server.session = Session(recognizer=self.recognizer, planner=Mock(), profile=Profile(None))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.session.close)
        threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.host = "127.0.0.1:%d" % self.server.server_port

    def request(self, body, mime="text/plain", **headers):
        client = http.client.HTTPConnection(self.host, timeout=4)
        self.addCleanup(client.close)
        client.request("POST", "/command", body, {
            "Origin": "http://" + self.host, "X-Abletonius": "1", "Content-Type": mime, **headers})
        response = client.getresponse()
        return response.status, response.read()

    def events(self, *args):
        status, raw = self.request(*args)
        self.assertEqual(status, 200)
        events = [json.loads(line) for line in raw.splitlines()]
        self.assertIsNone(events.pop())
        return events

    def test_origin_and_validation(self):
        self.assertEqual(self.request("/tracks", Origin="https://other.example")[0], 403)
        self.assertEqual(self.request("/tracks", Host="other.example")[0], 403)
        self.assertEqual(self.request("/tracks", **{"X-Abletonius": ""})[0], 403)
        self.assertEqual(self.request(" ")[0], 400)
        self.assertEqual(self.request(b"bad", "audio/wav")[0], 400)
        with self.server.session.busy:
            self.assertEqual(self.request("/tracks")[0], 409)

    @patch("studio.live", return_value={"tracks": [{"name": "Test Track"}]})
    def test_voice_uses_the_same_session_after_errors(self, live):
        for cmd in ("/quit", "/listen", "/recreate"):
            self.assertTrue(self.events(cmd))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(4096))
        events = self.events(buf.getvalue(), "audio/wav")
        self.recognizer.transcribe.assert_called_once_with(buf.getvalue())
        self.assertEqual(events[0]["transcript"], "Slash tracks.")
        self.assertIn("Test Track", "".join(e.get("output", "") for e in events))
        self.assertIn("Test Track", "".join(e["output"] for e in self.events("/tracks")))
