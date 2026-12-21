"""Live control surface. Keep external dependencies out of Live's interpreter."""
import json
import time
from pathlib import Path

ROOT = Path.home() / ".abletonius"


def publish(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, allow_nan=False), encoding="utf8")
    temp.replace(path)


def write_clip(track, action, note_type):
    if not track.has_midi_input:
        raise ValueError("Select a MIDI track with an instrument")
    length, notes = action["beats"], action["notes"]
    if not 0 < length <= 256 or not 1 <= len(notes) <= 512:
        raise ValueError("Expected 1-512 notes and at most 256 beats")
    specs = []
    for pitch, start, duration, velocity in notes:
        if not (type(pitch) is int and 0 <= pitch <= 127 and
                type(velocity) is int and 1 <= velocity <= 127 and
                0 <= start < length and 0 < duration <= length - start + 1e-6):
            raise ValueError("Invalid note or note outside loop")
        specs.append(note_type(pitch=pitch, start_time=float(start),
                               duration=float(duration), velocity=velocity))
    for index, slot in enumerate(track.clip_slots):
        if not slot.has_clip:
            slot.create_clip(float(length))
            try:
                slot.clip.add_new_notes(tuple(specs))
                slot.clip.name = "Abletonius"
            except Exception:
                slot.delete_clip()
                raise
            slot.fire()
            return "Launched scene slot %d (%d notes)" % (index + 1, len(notes))
    raise ValueError("Add an empty scene first")


def effect(root, name, depth=2):
    for item in root.children:
        if item.name.casefold() == name.casefold() and item.is_loadable:
            return item
        if depth and item.is_folder and not item.is_loadable:
            found = effect(item, name, depth - 1)
            if found is not None:
                return found


def execute(song, browser, action, note_type):
    track = song.view.selected_track
    op = action["op"]
    if op == "stop":
        song.stop_playing()
        return "Stopped"
    if op == "play":
        song.start_playing()
        return "Playing"
    target = [list(song.tracks).index(track), track.name]
    if op == "state":
        return dict(target=target, bpm=song.tempo,
                    bar=4 * song.signature_numerator / song.signature_denominator,
                    devices=[dict(name=d.name, params=[p.name for p in d.parameters][:128])
                             for d in track.devices])
    if action.get("target") != target:
        raise ValueError("Selected track changed. Please repeat.")
    if op == "clip":
        return write_clip(track, action, note_type)
    if op == "effect":
        item = effect(browser.audio_effects, action["name"])
        if item is None:
            raise ValueError("Effect unavailable. Load it manually in Live.")
        if getattr(browser, "hotswap_target", None) is not None:
            raise ValueError("Exit Hot-Swap mode first")
        browser.load_item(item)
        return "Requested " + item.name
    if op == "set":
        matches = [p for d in track.devices if d.name == action["device"]
                   for p in d.parameters if p.name == action["param"]]
        value = action["percent"]
        if len(matches) != 1 or not 0 <= value <= 100:
            raise ValueError("Need one matching parameter and 0-100 percent")
        p = matches[0]
        p.value = p.min + (p.max - p.min) * value / 100
        return p.name + " = " + str(p)
    raise ValueError("Unsupported operation")


def create_instance(c_instance):
    import Live
    from _Framework.ControlSurface import ControlSurface

    class Bridge(ControlSurface):
        def update_display(self):
            super().update_display()
            for path in ROOT.glob("*.request"):
                try:
                    path.replace(path.with_suffix(".working"))
                except OSError:
                    continue
                work = path.with_suffix(".working")
                try:
                    req = json.loads(work.read_text(encoding="utf8"))
                    if time.time() > req["expires"]:
                        continue
                    result = execute(self.song(), Live.Application.get_application().browser,
                                     req["action"], Live.Clip.MidiNoteSpecification)
                    reply = {"result": result}
                except Exception as exc:
                    reply = {"error": str(exc)}
                finally:
                    work.unlink()
                publish(path.with_suffix(".reply"), reply)
                break

    ROOT.mkdir(exist_ok=True)
    return Bridge(c_instance)
