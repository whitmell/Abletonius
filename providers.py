"""Speech and planning backends. Local providers never fall back to a cloud service."""
import io
import json
import os
from http.client import HTTPConnection, HTTPException

MODELS = ("qwen3:8b", "qwen3:4b-instruct")
WHISPER = "small.en"
VOCABULARY = ("Ableton Live music production. MIDI, bass, bassline, bass guitar, Abel Bass, "
              "Upright Bass, Grand Piano, 808 Core Kit, hi-hats, snare, kick, Dorian, "
              "drum and bass, DnB, liquid, jungle, neurofunk, reggae, one-drop, steppers, "
              "dub, hip-hop, boom bap, lo-fi, trap, syncopation, swing, "
              "Reverb, Delay, EQ Eight, Auto Filter, Saturator, Compressor, Dry/Wet. "
              "Slash groove, slash keys, slash drums, slash bass, slash styles. "
              "Slash live, slash analyze, slash compare, slash feedback, slash reference, slash recreate.")


def object_schema(**fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


STRING = {"type": "string"}
NUMBER = {"type": "number"}
NOTES = {"type": "array", "minItems": 1, "maxItems": 512, "items": {
    "type": "array", "minItems": 4, "maxItems": 4, "items": NUMBER}}
FIELDS = {
    "bassline": ("key", "mode", "bars", "style", "syncopation", "humanization", "variation"),
    "edit": ("kind", "first", "last", "amount"),
    "replace": ("name",), "audition": ("name",), "end_preview": (), "undo": (),
    "play": (), "stop": (), "hum": (), "create": ("kind", "name"), "select": ("name",),
    "rename": ("name",), "instrument": ("name",), "effect": ("name",), "search": ("name",),
    "tempo": ("bpm",), "set": ("device", "param", "percent"), "clip": ("beats", "notes"),
}
INTEGER = {"type": "integer"}
ACTION = object_schema(op={"type": "string", "enum": list(FIELDS)},
                       kind={"enum": ["midi", "audio", "vary", "swing", "humanize", "transpose"]},
                       name=STRING, number={"type": "integer"}, bpm=NUMBER, device=STRING,
                       param=STRING, percent=NUMBER, beats=NUMBER, notes=NOTES,
                       key=STRING, mode=STRING, bars=INTEGER, style=STRING, syncopation=NUMBER,
                       humanization=NUMBER, variation=NUMBER, first=INTEGER, last=INTEGER, amount=NUMBER)
ACTION["required"] = ["op"]
FORMAT = object_schema(actions={"type": "array", "maxItems": 24, "items": ACTION})
FORMAT["properties"]["message"] = STRING


def validate_plan(result):
    """Reject malformed or mixed operations before sending any part to Live."""
    if not isinstance(result, dict):
        raise ValueError("Expected an action plan")
    actions = result.get("actions")
    if not isinstance(actions, list) or not 1 <= len(actions) <= 24:
        raise ValueError(result.get("message") or "Request 1 to 24 actions")
    for action in actions:
        op = action.get("op") if isinstance(action, dict) else None
        if not isinstance(op, str) or op not in FIELDS:
            raise ValueError("Unsupported action")
        fields = ("number",) if op == "select" and "number" in action else FIELDS[op]
        if set(action) != {"op", *fields}:
            raise ValueError(f"Unexpected or missing arguments for {op}. Please rephrase.")
        for field in fields:
            value = action[field]
            if field in ("name", "device", "param", "style", "key", "mode"):
                if not isinstance(value, str) or (op != "search" and not value.strip()):
                    raise ValueError(f"Invalid {field} for {op}")
            elif field == "kind" and op == "edit":
                if value not in ("vary", "swing", "humanize", "transpose"):
                    raise ValueError("Unsupported edit")
            elif field == "kind" and value not in ("midi", "audio"):
                raise ValueError("Expected a MIDI or audio track")
            elif field in ("first", "last", "bars") and type(value) is not int:
                raise ValueError("Bar numbers must be integers")
            elif field in ("amount", "variation", "syncopation", "humanization") and type(value) not in (float, int):
                raise ValueError(f"Invalid {field}")
            elif field == "number" and (type(value) is not int or value < 1):
                raise ValueError("Invalid track number")
            elif field in ("bpm", "percent"):
                low, high = (20, 999) if field == "bpm" else (0, 100)
                if type(value) not in (float, int) or not low <= value <= high:
                    raise ValueError(f"Invalid {field}")
    return actions


class Ollama:
    def __init__(self, model=MODELS[0]):
        if model not in MODELS:
            raise ValueError("Choose a supported local Qwen model")
        self.model = model

    def generate(self, messages):
        return self._chat(messages, FORMAT)

    def answer(self, messages):
        schema = object_schema(answer=STRING, sources={"type": "array", "items": {"type": "integer"}})
        return self._chat(messages, schema)

    def _chat(self, messages, schema):
        payload = dict(model=self.model, messages=messages, stream=False, think=False,
                       format=schema, options=dict(temperature=0, num_ctx=8192, num_predict=4096))
        conn = HTTPConnection("127.0.0.1", 11434, timeout=180)
        try:
            conn.request("POST", "/api/chat", json.dumps(payload), {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status == 404:
                raise RuntimeError(f"Missing local model. Run ollama pull {self.model}")
            if response.status != 200:
                raise RuntimeError(f"Ollama returned HTTP {response.status}. Check ollama ps and server logs.")
            data = json.load(response)
        except (OSError, HTTPException) as exc:
            raise RuntimeError("Local Ollama unavailable. Start Ollama and check ollama list.") from exc
        finally:
            conn.close()
        if data.get("done_reason") == "length":
            raise ValueError("Plan too long. Try a shorter loop or fewer parts.")
        return json.loads(data["message"]["content"])


class Whisper:
    def __init__(self):
        self.model = None

    def transcribe(self, wav):
        if self.model is None:
            from faster_whisper import WhisperModel
            try:
                self.model = WhisperModel(WHISPER, device="cpu", compute_type="int8",
                                          cpu_threads=6, local_files_only=True)
            except (OSError, ValueError, RuntimeError) as exc:
                raise RuntimeError("Cannot load local speech model. Run python providers.py to cache it.") from exc
        segments, _ = self.model.transcribe(io.BytesIO(wav), language="en", beam_size=3,
                                            initial_prompt=VOCABULARY,
                                            condition_on_previous_text=False, vad_filter=True,
                                            vad_parameters=dict(min_silence_duration_ms=450))
        return " ".join(s.text.strip() for s in segments).strip()


class Cloud:
    def __init__(self):
        self._client = None

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(timeout=45, max_retries=1)
        return self._client

    def transcribe(self, wav):
        return self.client.audio.transcriptions.create(
            model="gpt-4o-mini-transcribe", prompt=VOCABULARY,
            file=("command.wav", wav, "audio/wav")).text

    def generate(self, messages):
        answer = self.client.chat.completions.create(
            model=os.getenv("ABLETONIUS_MODEL", "gpt-4.1-mini"),
            response_format={"type": "json_object"}, messages=messages)
        return json.loads(answer.choices[0].message.content)


if __name__ == "__main__":
    from faster_whisper import WhisperModel
    WhisperModel(WHISPER, device="cpu", compute_type="int8")
    print("Cached", WHISPER)
