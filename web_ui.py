"""Loopback-only web client for the local Abletonius command session."""
import argparse
import io
import json
import queue
import threading
import wave
import webbrowser
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import studio

WEB = Path(__file__).parent / "web"
FILES = {"/mic.js": ("mic.js", "text/javascript"),
         "/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/orb.js": ("orb.js", "text/javascript"), "/style.css": ("style.css", "text/css")}


class Session:
    """Own the CLI loop, including its SQLite connection, on one worker."""
    def __init__(self, **options):
        self.requests = queue.Queue()
        self.busy = threading.Lock()
        self.events = None
        self.worker = threading.Thread(target=self.run, args=(options,), daemon=True)
        self.worker.start()

    def run(self, options):
        try:
            # In this standalone process HTTP diagnostics go to stderr.
            with redirect_stdout(self):
                studio.main(interface=self, **options)
        finally:
            if self.events is not None:
                self.events.put({"output": "Error: Command session ended. Restart the server."})
                self.events.put(None)

    def read(self):
        if self.events is not None:
            self.events.put(None)
            self.events = None
        job = self.requests.get()
        if job is None:
            raise EOFError
        command, self.events = job
        return command

    def transcript(self, command):
        self.events.put({"transcript": command})

    def write(self, text):
        if self.events is not None and text:
            self.events.put({"output": text})
        return len(text)

    def flush(self):
        pass

    def close(self):
        self.requests.put(None)
        self.worker.join(timeout=2)


def decode(body, mime):
    if mime == "text/plain":
        command = body.decode().strip()
        if command and len(command) <= 4096:
            return command
    elif mime == "audio/wav":
        with wave.open(io.BytesIO(body)) as audio:
            channels, width, rate, frames, *_ = audio.getparams()
            if (channels == 1 and width == 2 and 8000 <= rate <= 96000
                    and 0 < frames <= rate * 61 and len(audio.readframes(frames)) == frames * 2):
                return body
    raise ValueError("Invalid input")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def allowed(self, post=False):
        host = self.headers.get("Host")
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            return False
        return not post or (self.headers.get("Origin") == f"http://{host}"
                            and self.headers.get("X-Abletonius") == "1")

    def begin(self, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path in FILES:
            name, mime = FILES[self.path]
            self.begin(mime)
            self.wfile.write((WEB / name).read_bytes())
        elif self.path == "/status":
            try:
                state = studio.live(dict(op="state"), timeout=1.5)
                data = dict(connected=True, bpm=state["bpm"])
            except (ValueError, OSError, KeyError):
                data = dict(connected=False)
            self.begin("application/json")
            self.wfile.write(json.dumps(data).encode())
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.allowed(True) or self.path != "/command":
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 12_000_000:
                return self.send_error(413)
            job = decode(self.rfile.read(size), self.headers.get_content_type())
        except (ValueError, EOFError, wave.Error):
            return self.send_error(400)
        session = self.server.session
        if not session.busy.acquire(False):
            return self.send_error(409)
        try:
            if not session.worker.is_alive():
                return self.send_error(503)
            self.begin("application/x-ndjson")
            events = queue.Queue()
            session.requests.put((job, events))
            connected = True
            while True:
                try:
                    event = events.get(timeout=1)
                except queue.Empty:
                    if not session.worker.is_alive():
                        break
                    continue
                if connected:
                    try:
                        self.wfile.write((json.dumps(event) + "\n").encode())
                    except OSError:
                        connected = False
                if event is None:
                    break
        finally:
            session.busy.release()


def serve():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("Abletonius", url, "  Ctrl+C to stop", flush=True)
        server.session = Session()
        try:
            if not args.no_browser:
                webbrowser.open(url)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.session.close()


if __name__ == "__main__":
    serve()
