"""Live control surface. Keep external dependencies out of Live's interpreter."""
import json
import re
from difflib import SequenceMatcher
import time
from pathlib import Path

ROOT = Path.home() / ".abletonius"


def publish(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, allow_nan=False), encoding="utf8")
    temp.replace(path)


def write_clip(track, action, note_type, pending=None, view=None):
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
            if pending is not None:
                pending.append(slot)
                return "Prepared slot %d" % (index + 1)
            if view is not None:
                view.highlighted_clip_slot = slot
            slot.fire()
            return "Launched scene slot %d (%d notes)" % (index + 1, len(notes))
    raise ValueError("Add an empty scene first")


def music_words(text):
    text = re.sub(r"\bbase(?=lines?\b|drums?\b|\b)", "bass", text, flags=re.I)
    text = re.sub(r"\bable[\s-]+bass\b", "Abel Bass", text, flags=re.I)
    return text


def name_key(name):
    return re.sub(r"[\W_]+", "", music_words(stem(name)).casefold())


def closest(names, query, kind):
    """Prefer literal names, then phonetic aliases, then isolated high scores."""
    literal = [n for n in names if n.casefold() == query.casefold()]
    if literal:
        return literal[0]
    key = name_key(query)
    if not key:
        return None
    digits = re.findall(r"\d+", key)
    scores = []
    for name in names:
        other = name_key(name)
        if key == other:
            scores.append((1., name))
        elif (len(key) >= 4 and abs(len(other) - len(key)) <= max(2, len(key) // 3)
              and digits == re.findall(r"\d+", other)):
            ratio = SequenceMatcher(None, key, other).ratio()
            if ratio >= .74:
                scores.append((ratio, name))
    scores.sort(reverse=True)
    if not scores:
        return None
    score, best = scores[0]
    if score == 1 and (len(scores) == 1 or scores[1][0] < 1):
        return best
    if score >= .84 and (len(scores) == 1 or score - scores[1][0] >= .07):
        return best
    raise ValueError("Please clarify the %s. Close matches: %s" %
                     (kind, ", ".join(n for _, n in scores[:5])))


def effects(root, depth=2):
    for item in root.children:
        if item.is_loadable:
            yield item
        elif depth and item.is_folder:
            yield from effects(item, depth - 1)


def effect(root, name):
    items = {}
    for item in effects(root):
        if item.name.casefold() == name.casefold():
            return item
        items.setdefault(item.name, item)
    return items.get(closest(items, name, "effect"))


def track_id(song, track):
    tracks = list(song.tracks)
    return [tracks.index(track) if track in tracks else -1, track.name]


def label(action):
    name = action["name"].strip()
    if not name or len(name) > 100:
        raise ValueError("Use a name of 1-100 characters")
    return name


class Library:
    """Walk Live's browser incrementally so indexing yields to the display loop."""
    def __init__(self):
        self.previous = []
        self.previewing = False
        self.reset()

    def reset(self):
        self.items = {}
        self.scan = None
        self.ready = False
        self.error = None

    def walk(self, root, depth=0):
        for item in root.children:
            name = item.name
            if item.is_loadable and not name.lower().endswith(
                    (".wav", ".aif", ".aiff", ".mp3", ".flac", ".alc", ".mid")):
                self.items.setdefault(name, item)
            yield
            if depth < 10 and (item.is_folder or depth == 0 or
                               (item.is_loadable and "." not in name)):
                yield from self.walk(item, depth + 1)

    def roots(self, browser):
        for key in ("instruments", "drums", "sounds"):
            root = getattr(browser, key, None)
            if root is not None:
                yield from self.walk(root)

    def poll(self, browser):
        if self.error:
            raise ValueError(self.error)
        if not self.ready and self.scan is None:
            self.scan = self.roots(browser)
        return sorted(self.items, key=str.casefold) if self.ready else None

    def tick(self):
        if self.scan is None:
            return
        deadline = time.monotonic() + .012
        try:
            while time.monotonic() < deadline:
                next(self.scan)
        except StopIteration:
            self.scan = None
            self.ready = True
        except Exception as exc:
            self.scan = None
            self.error = "Library scan failed: " + str(exc)


def instrument(track):
    if not track.devices:
        return None
    import Live
    found = [d for d in track.devices if d.type == Live.Device.DeviceType.instrument]
    return found[0] if len(found) == 1 else None


def stem(name):
    return name[:-4] if name.lower().endswith((".adg", ".adv")) else name


def swap(track, browser, action, library):
    device = instrument(track)
    if device is None or not track.has_midi_input:
        raise ValueError("Select a MIDI track with one instrument")
    if device.name != action["expected"]:
        raise ValueError("Instrument changed. Please repeat.")
    if browser.hotswap_target is not None:
        raise ValueError("Exit Hot-Swap mode first")
    previous = next((entry for entry in library.previous if entry[0] == track), None)
    undo = action["op"] == "undo"
    if undo:
        if not previous or device.name != previous[1]:
            raise ValueError("No matching instrument change to undo on this track")
        name = previous[2]
    else:
        name = action["name"]
        originals = [n for n in library.items if stem(n).casefold() == device.name.casefold()]
        if len(originals) != 1:
            raise ValueError("Cannot identify a unique preset to restore. Use /audition instead.")
        original = originals[0]
    item = library.items.get(name)
    if item is None or not item.is_loadable:
        raise ValueError("Preset unavailable. Try /refresh")
    if stem(name).casefold() == device.name.casefold():
        raise ValueError("That instrument is already loaded")
    if library.previewing:
        browser.stop_preview()
        library.previewing = False
    try:
        browser.hotswap_target = device
        if browser.hotswap_target != device:
            raise ValueError("Live did not accept the instrument as a Hot-Swap target")
        browser.load_item(item)
    finally:
        browser.hotswap_target = None
    if previous:
        library.previous.remove(previous)
    if not undo:
        library.previous.append((track, stem(name), original))
    return stem(name)


def selected_slot(song, track):
    slots = list(track.clip_slots)
    selected = getattr(song.view, "highlighted_clip_slot", None)
    if selected in slots and selected.has_clip:
        return slots.index(selected)
    playing = getattr(track, "playing_slot_index", -1)
    if 0 <= playing < len(slots) and slots[playing].has_clip:
        return playing
    filled = [i for i, slot in enumerate(slots) if slot.has_clip]
    if len(filled) == 1:
        return filled[0]
    raise ValueError("Select a Session MIDI clip to edit.")


def loop_notes(clip):
    return clip.get_notes_extended(0, 128, float(clip.loop_start),
                                   float(clip.loop_end - clip.loop_start))


def note_key(note):
    return (note.start_time, note.pitch, note.duration, note.velocity, note.note_id)


def snapshot(song, track):
    index = selected_slot(song, track)
    clip = track.clip_slots[index].clip
    if not clip.is_midi_clip or clip.is_recording:
        raise ValueError("Select a MIDI clip that is not recording")
    notes = sorted(loop_notes(clip), key=note_key)
    if not 1 <= len(notes) <= 512:
        raise ValueError("Choose a loop with 1-512 notes")
    return dict(slot=index, name=clip.name, start=clip.loop_start,
                beats=clip.loop_end - clip.loop_start,
                bar=4 * clip.signature_numerator / clip.signature_denominator,
                ids=[n.note_id for n in notes],
                notes=[[n.pitch, n.start_time - clip.loop_start, n.duration, n.velocity]
                       for n in notes])


def edit_copy(song, track, action):
    source = snapshot(song, track)
    if source != action["source"]:
        raise ValueError("Clip or selection changed during the edit. Please repeat.")
    slots = list(track.clip_slots)
    dest = next((slot for slot in slots if not slot.has_clip), None)
    if dest is None:
        raise ValueError("Add an empty Session slot for the variation")
    changes = action["changes"]
    if not changes:
        raise ValueError("No notes would change")
    for i, pitch, start, length, velocity in changes:
        if not (type(i) is int and 0 <= i < len(source["notes"]) and
                type(pitch) is int and 0 <= pitch <= 127 and 1 <= velocity <= 127
                and 0 <= start < source["beats"] and 0 < length <= source["beats"] - start + 1e-6):
            raise ValueError("Invalid note change")
    slots[source["slot"]].duplicate_clip_to(dest)
    try:
        clip = dest.clip
        ordered = sorted(loop_notes(clip), key=note_key)
        if [[n.pitch, n.start_time - clip.loop_start, n.duration, n.velocity]
                for n in ordered] != source["notes"]:
            raise ValueError("Could not verify duplicated notes")
        changes_by_id = {ordered[i].note_id: values for i, *values in changes}
        subset = clip.get_notes_by_id(tuple(changes_by_id))
        if len(subset) != len(changes):
            raise ValueError("Could not match notes in copy")
        for note in subset:
            pitch, start, duration, velocity = changes_by_id[note.note_id]
            note.pitch = pitch
            note.start_time = float(source["start"] + start)
            note.duration = float(duration)
            note.velocity = float(velocity)
        clip.apply_note_modifications(subset)
        expected = list(source["notes"])
        for i, *values in changes:
            expected[i] = values
        actual = [[n.pitch, n.start_time - clip.loop_start, n.duration, n.velocity]
                  for n in loop_notes(clip)]
        if len(actual) != len(expected) or any(
                abs(a - b) > .001 for row, wanted in zip(sorted(actual), sorted(expected))
                for a, b in zip(row, wanted)):
            raise ValueError("Live could not apply the variation exactly. Original preserved.")
        clip.name = "Variation of " + source["name"][:80]
    except Exception:
        dest.delete_clip()
        raise
    song.view.highlighted_clip_slot = dest
    dest.fire()
    return "Launched variation in slot %d (%d notes changed)" % (slots.index(dest) + 1, len(changes))


def execute(song, browser, action, note_type, library=None):
    track = song.view.selected_track
    op = action["op"]
    if op == "stop":
        song.stop_playing()
        return "Stopped"
    if op == "play":
        song.start_playing()
        return "Playing"
    if op == "catalog":
        if action.get("refresh"):
            library.reset()
        return library.poll(browser)
    if op == "effects":
        return sorted({item.name for item in effects(browser.audio_effects)}, key=str.casefold)
    target = track_id(song, track)
    if op == "state":
        synth = instrument(track) if library is not None else None
        return dict(target=target, bpm=song.tempo, instrument=synth.name if synth else None,
                    effect_catalog=True, clip_readback=True,
                    root_note=getattr(song, "root_note", 0),
                    scale_name=getattr(song, "scale_name", "Major"),
                    scale_mode=bool(getattr(song, "scale_mode", False)),
                    tracks=[dict(name=t.name, midi=t.has_midi_input) for t in song.tracks],
                    bar=4 * song.signature_numerator / song.signature_denominator,
                    devices=[dict(name=d.name, params=[p.name for p in d.parameters][:128])
                             for d in track.devices])
    if action.get("target") != target:
        raise ValueError("Selected track changed. Please repeat.")
    if op == "create":
        name = label(action)
        create = {"midi": song.create_midi_track, "audio": song.create_audio_track}
        create[action["kind"]](-1)
        new = list(song.tracks)[-1]
        new.name = name
        song.view.selected_track = new
        return track_id(song, new)
    if op == "select":
        index = action["index"]
        if type(index) is not int or not 0 <= index < len(song.tracks):
            raise ValueError("Unknown track number")
        selected = song.tracks[index]
        if selected.name != action["name"]:
            raise ValueError("Track list changed. Please repeat.")
        song.view.selected_track = selected
        return track_id(song, selected)
    if op == "tempo":
        bpm = action["bpm"]
        if not 20 <= bpm <= 999:
            raise ValueError("Tempo must be 20-999 BPM")
        song.tempo = bpm
        return song.tempo
    if target[0] < 0:
        raise ValueError("Select a regular track first")
    if op == "read_clip":
        return snapshot(song, track)
    if op == "edit_copy":
        return edit_copy(song, track, action)
    if op == "inspect":
        return dict(target=target, devices=[d.name for d in track.devices],
                    volume=track.mixer_device.volume.value, pan=track.mixer_device.panning.value,
                    clips=[[i, s.clip.name, s.clip.length, len(s.clip.get_notes_extended(
                        0, 128, 0., float(s.clip.length)))] for i, s in enumerate(track.clip_slots)
                        if s.has_clip and s.clip.is_midi_clip])
    if op in ("replace", "undo"):
        return swap(track, browser, action, library)
    if op == "audition":
        item = library.items.get(action["name"])
        if item is None:
            raise ValueError("Preset unavailable")
        browser.preview_item(item)
        library.previewing = True
        return "Requested browser preview for " + item.name
    if op == "end_preview":
        if library.previewing:
            browser.stop_preview()
            library.previewing = False
        return "Preview stopped"
    if op == "rename":
        track.name = label(action)
        return track_id(song, track)
    if op == "instrument":
        if not track.has_midi_input or track.devices:
            raise ValueError("Use an empty MIDI track to avoid replacing devices")
        if getattr(browser, "hotswap_target", None) is not None:
            raise ValueError("Exit Hot-Swap mode first")
        item = library.items.get(action["name"])
        if item is None:
            raise ValueError("Instrument unavailable. Refresh the library.")
        browser.load_item(item)
        return "Requested " + item.name
    if op == "ensemble":
        pending = []
        parts = action["parts"]
        if len({part["target"][0] for part in parts}) != len(parts):
            raise ValueError("Use one clip per track for simultaneous launch")
        for part in parts:
            index, name = part["target"]
            if not 0 <= index < len(song.tracks) or song.tracks[index].name != name:
                raise ValueError("Track list changed before launch")
        for part in parts:
            write_clip(song.tracks[part["target"][0]], part, note_type, pending)
        for slot in pending:
            slot.fire()
        return "Launched %d clips together" % len(pending)
    if op == "clip":
        return write_clip(track, action, note_type, view=song.view)
    if op == "effect":
        item = effect(browser.audio_effects, action["name"])
        if item is None:
            raise ValueError("Effect unavailable. Load it manually in Live.")
        if getattr(browser, "hotswap_target", None) is not None:
            raise ValueError("Exit Hot-Swap mode first")
        browser.load_item(item)
        return "Requested " + item.name
    if op == "set":
        device = closest([d.name for d in track.devices], action["device"], "device")
        matches = [p for d in track.devices if d.name == device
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
        library = Library()

        def update_display(self):
            super().update_display()
            self.library.tick()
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
                                     req["action"], Live.Clip.MidiNoteSpecification, self.library)
                    reply = {"result": result}
                except Exception as exc:
                    reply = {"error": str(exc)}
                finally:
                    work.unlink()
                publish(path.with_suffix(".reply"), reply)
                break

    ROOT.mkdir(exist_ok=True)
    return Bridge(c_instance)
