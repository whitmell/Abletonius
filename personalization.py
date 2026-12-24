"""Explicit local preferences and optional command feedback. No audio or model calls."""
import json
import math
import re
import sqlite3
import time

from genres import STYLES, genre
from music import local_music


def phrase_key(text):
    return " ".join(text.casefold().strip(" .!?").split())


def tokens(text):
    return set(re.findall(r"[a-z0-9#]+", text.casefold())) - {
        "a", "an", "the", "to", "i", "my", "in", "on", "and", "me", "give",
        "please", "make", "create", "add", "use", "new", "track", "with", "for"}


class Profile:
    def __init__(self, root):
        self.path = root / "personalization.sqlite3" if root is not None else None
        self.last = None
        self.db = None
        if self.path is not None and self.path.exists():
            self.open()

    def open(self):
        if self.db is None:
            if self.path is not None:
                self.path.parent.mkdir(exist_ok=True, parents=True)
            self.db = sqlite3.connect(self.path or ":memory:", timeout=2)
            self.db.execute("PRAGMA secure_delete=ON")
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT DEFAULT CURRENT_TIMESTAMP,
                    command TEXT, state TEXT, actions TEXT, result TEXT, error TEXT, ms INTEGER,
                    parent INTEGER, feedback TEXT, reason TEXT);
            """)
        return self.db

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def get(self, key, default=None):
        row = self.db and self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        with self.open() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    @property
    def enabled(self):
        return self.get("enabled", True)

    @property
    def logging(self):
        return self.get("logging", False)

    def preferences(self):
        if not self.db:
            return {}
        return {k: json.loads(v) for k, v in self.db.execute(
            "SELECT key,value FROM settings WHERE key NOT IN ('enabled','logging') ORDER BY key")}

    def expand(self, command):
        if self.enabled and not command.startswith("/"):
            return self.get("alias "+phrase_key(command), command)
        return command

    def music(self, action):
        if self.enabled and action["op"] == "edit" and "amount" not in action:
            key = {"humanize": "humanization", "vary": "variation"}.get(action["kind"])
            if key and self.get(key) is not None:
                return dict(action, amount=self.get(key)/100)
        if not self.enabled or action["op"] not in ("groove", "bassline"):
            return action
        result = dict(action)
        style = genre(action.get("style", "")) or action.get("style", "")
        def default(key):
            return self.get(style+" "+key, self.get(key))
        for key in ("swing", "humanization", "variation"):
            value = default(key)
            if value is not None:
                result.setdefault(key, value/100)
        if action["op"] == "groove" and action.get("part", "groove") == "groove" and style in STYLES:
            g = STYLES[style]
            if default("bpm") is not None:
                result.setdefault("bpm", default("bpm"))
            presets = [default("drums"), default("bass"), default("keys")]
            if any(presets):
                result.setdefault("instruments", [p or base for p, base in zip(
                    presets, (g.kit, g.instrument, "E-Piano Basic"))])
        return result

    def retrieve(self, command):
        """Short, relevant hints for the local planner. Never replay saved actions."""
        if not self.enabled or not self.db:
            return []
        query = tokens(command)
        hints = []
        for key, value in self.preferences().items():
            if key.startswith("alias ") or key == "scoring":
                continue
            scope = key.split()[0]
            if scope in STYLES and scope != genre(command):
                continue
            unit = "%" if key.split()[-1] in ("swing", "humanization", "variation") else ""
            text = f"{key} {value}{unit}"
            overlap = len(query & tokens(text))
            if overlap:
                hints.append((overlap, text))
        if self.logging:
            rows = self.db.execute("""SELECT coalesce(parent.command, e.command),e.actions
                FROM events AS e LEFT JOIN events AS parent ON parent.id=e.parent
                WHERE e.feedback='accept' AND e.error IS NULL ORDER BY e.id DESC LIMIT 100""")
            for previous, actions in rows:
                overlap = len(query & tokens(previous))
                if overlap >= 2:
                    # Omit track identifiers, MIDI dumps and arbitrary feedback text.
                    example = [{k: v for k, v in a.items() if k in
                                ("op","kind","name","device","param","amount","percent","bpm")}
                               for a in json.loads(actions) if isinstance(a, dict)]
                    hints.append((overlap, f"Accepted {previous[:160]} -> {example}"[:450]))
        return [text for _, text in sorted(hints, key=lambda pair: -pair[0])[:4]]

    def learn_pass(self, args, session):
        match = re.fullmatch(r"pass (\d+) over (\d+)", args.casefold())
        if not match or session is None:
            raise ValueError("Use /prefer pass 2 over 0 after a refinement run.")
        a, b = map(int, match.groups())
        if a == b or max(a,b) >= len(session.passes):
            raise ValueError("Choose two different measured passes.")
        good, bad = (session.passes[i][1].get("components") for i in (a,b))
        if not good or not bad or good.keys() != bad.keys():
            raise ValueError("Both passes need the musical score breakdown.")
        weights = self.get("scoring", {})
        for k, value in good.items():
            # Emphasize attributes that were closer on the preferred take.
            difference = (bad[k]-value)/max(.5, value+bad[k])
            weights[k] = round(max(.5, min(2., weights.get(k, 1.)*math.exp(.4*difference))), 4)
        self.put("scoring", weights)
        return f"Saved preference for pass {a} over {b}. Applies on the next /refine."

    def handle(self, key, args, preset, session=None):
        args = args.strip()
        lower = phrase_key(args)
        if key == "/prefs":
            if lower in ("on", "off"):
                self.put("enabled", lower == "on")
            elif lower:
                raise ValueError("Use /prefs, /prefs on or /prefs off.")
            rows = [f"Personalization {'on' if self.enabled else 'off'} | Feedback logging "
                    f"{'on' if self.logging else 'off'}"]
            rows.extend(f"{k} = {v}" for k,v in self.preferences().items())
            return "\n".join(rows)
        if key == "/prefer":
            if lower.startswith("pass "):
                return self.learn_pass(lower, session)
            fields = "bass|drums|keys|swing|bpm|humanization|variation"
            match = re.search(rf"(?:^| )({fields}) (.+)$", args, re.I)
            if not match:
                raise ValueError("Try /prefer liquid bass Sub Mellow or /prefer swing 56.")
            scope = args[:match.start()].strip()
            field, value = match.groups()
            style = genre(scope, exact=True) if scope else ""
            if scope and not style:
                raise ValueError("Unknown style. See /styles.")
            field = field.casefold()
            name = (style+" "+field).strip()
            if field in ("bass", "drums", "keys"):
                value = preset(value)
            else:
                value = int(re.sub(r"\s*(%|percent|bpm)$", "", value.casefold()))
                lo, hi = {"swing": (50,75), "bpm": (20,999)}.get(field, (0,100))
                if not lo <= value <= hi:
                    raise ValueError(f"Choose {lo}–{hi} for {field}.")
            self.put(name, value)
            return f"Saved {name} = {value}"
        if key in ("/alias", "/remember"):
            label, sep, value = args.partition("=")
            label, value = phrase_key(label), value.strip()
            if not sep or not label or not value or len(args) > 320:
                raise ValueError("Use /alias my groove = /groove F minor 4 liquid or /remember piano = soft attack.")
            if key == "/alias":
                if label.startswith("/") or label in ("stop","stop listening","play","undo","quit"):
                    raise ValueError("Choose a distinct spoken phrase.")
                if value.split()[0] not in ("/groove","/bass","/drums","/keys","/swing","/humanize","/vary","/transpose"):
                    raise ValueError("Aliases support composition and clip editing only.")
                local_music(value)
            name = ("alias " if key == "/alias" else "note ")+label
            self.put(name, value)
            return f"Saved {name} = {value}"
        if key == "/forget":
            if lower not in self.preferences():
                raise ValueError("Specify a saved key exactly as shown by /prefs.")
            with self.db:
                self.db.execute("DELETE FROM settings WHERE key=?", (lower,))
            return f"Forgot {lower}"
        if key == "/feedback":
            return self.feedback(lower)
        if key in ("/accept", "/reject"):
            if not self.logging or self.last is None:
                raise ValueError("Enable /feedback on, then run a music command first.")
            with self.db:
                self.db.execute("UPDATE events SET feedback=?,reason=? WHERE id=?",
                                (key[1:], args, self.last))
            return f"Recorded {key[1:]} for #{self.last}."
        return None

    def feedback(self, args):
        if args in ("on","off"):
            self.put("logging", args == "on")
            self.last = None
        if not args or args in ("on","off","stats"):
            rows = self.db and self.db.execute("""SELECT count(*),count(parent),sum(error IS NOT NULL),
                    sum(feedback='accept'),sum(feedback='reject'),avg(ms) FROM events""").fetchone()
            total, corrections, errors, accepted, rejected, ms = rows or (0,)*6
            return (f"Feedback logging {'on' if self.logging else 'off'} | {total} commands | "
                    f"{corrections} corrections | {errors or 0} errors | {accepted or 0} accepted | "
                    f"{rejected or 0} rejected | mean {ms or 0:.0f} ms")
        if args == "list":
            rows = self.db and self.db.execute("SELECT id,command,feedback,error FROM events ORDER BY id DESC LIMIT 20")
            return "\n".join(f"#{i} {c} | {f or e or 'unrated'}" for i,c,f,e in (rows or [])) or "No events."
        if args == "clear":
            if self.db:
                with self.db:
                    self.db.execute("DELETE FROM events")
            self.last = None
            return "Cleared feedback history."
        match = re.fullmatch("(show|delete) ([0-9]+)", args)
        if not match or not self.db:
            raise ValueError("Use /feedback on, off, stats, list, show ID, delete ID or clear.")
        event = int(match[2])
        cursor = self.db.execute("SELECT * FROM events WHERE id=?", (event,))
        row = cursor.fetchone()
        if not row:
            raise ValueError("Unknown feedback ID.")
        if match[1] == "show":
            return "\n".join(f"{col[0]} = {v}" for col,v in zip(cursor.description,row))
        with self.db:
            self.db.execute("DELETE FROM events WHERE id=?", (event,))
            self.db.execute("UPDATE events SET parent=NULL WHERE parent=?", (event,))
        if self.last == event:
            self.last = None
        return f"Deleted #{event}."

    def execute(self, command, state, actions, run, parent=None):
        if not self.logging:
            return run()
        context = {k:state[k] for k in ("bpm","bar","target","instrument","scale_name","root_note") if k in state}
        start = time.perf_counter()
        result = error = None
        try:
            result = run()
            return result
        except Exception as exc:
            error = str(exc)
            raise
        finally:
            try:
                elapsed = round((time.perf_counter()-start)*1000)
                with self.db:
                    self.last = self.db.execute("""INSERT INTO events
                        (command,state,actions,result,error,ms,parent) VALUES (?,?,?,?,?,?,?)""",
                        (command,json.dumps(context),json.dumps(actions),json.dumps(result),
                         error,elapsed,parent)).lastrowid
            except (sqlite3.Error, TypeError, ValueError) as exc:
                self.last = None
                print("Feedback was not saved.", exc)
