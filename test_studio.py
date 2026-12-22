import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import numpy as np
from Abletonius import Library, closest, execute, music_words, write_clip
from melody import transcribe
from studio import demo, live, local_action, normalize_command, plan, prepare_clip, resolve, run_actions


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.slot = Mock(has_clip=False)
        self.track = Obj(name="Bass", has_midi_input=True, devices=[],
                         clip_slots=[Mock(has_clip=True), self.slot])
        self.song = Obj(tracks=[self.track], view=Obj(selected_track=self.track))
        self.clip = dict(op="clip", beats=4, notes=[[36, 0, .5, 95]])

    def test_hum_to_live(self):
        t = np.arange(24000)/48000
        x = np.concatenate([np.sin(2*np.pi*t*f) for f in (220, 0, 330, 440)])
        action = transcribe(x, 48000, 120)
        self.assertEqual([n[0] for n in action["notes"]], [57, 64, 69])
        self.assertAlmostEqual(action["notes"][1][1], 2, delta=.15)
        write_clip(self.track, action, Obj)
        self.track.clip_slots[0].create_clip.assert_not_called()
        self.slot.create_clip.assert_called_once_with(4)
        self.slot.fire.assert_called_once()

    def test_silence(self):
        with self.assertRaises(ValueError):
            transcribe(np.zeros(16000), 16000, 120)

    def test_invalid(self):
        self.clip["notes"][0][0] = 128
        with self.assertRaises(ValueError):
            write_clip(self.track, self.clip, Obj)
        self.slot.create_clip.assert_not_called()

    def test_swing_at_loop_end(self):
        note = [42, 3 + 2/3, .5, 70]
        clip = prepare_clip(dict(self.clip, notes=[note]))
        self.assertEqual(note[2], .5)
        write_clip(self.track, clip, Obj)
        spec = self.slot.clip.add_new_notes.call_args.args[0][0]
        self.assertEqual(spec.start_time, note[1])
        self.assertAlmostEqual(spec.duration, 1/3)

    def test_note_diagnostics(self):
        for field, value, message in ((0, 128, "pitch"), (1, 4, "start"),
                                      (2, 0, "duration"), (3, 0, "velocity")):
            note = [42, 3.5, .5, 90]
            note[field] = value
            with self.assertRaisesRegex(ValueError, "Note 2: " + message):
                prepare_clip(dict(self.clip, notes=self.clip["notes"] + [note]))

    def test_rollback(self):
        self.slot.clip.add_new_notes.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            write_clip(self.track, self.clip, Obj)
        self.slot.delete_clip.assert_called_once()

    def test_changed_track(self):
        with self.assertRaises(ValueError):
            execute(self.song, None, dict(self.clip, target=[1, "Other"]), Obj)

    def test_effect(self):
        browser = Mock(hotswap_target=None)
        item = Obj(name="Reverb", is_loadable=True)
        browser.audio_effects.children = [item]
        execute(self.song, browser, dict(op="effect", name="Reverb", target=[0,"Bass"]), Obj)
        browser.load_item.assert_called_once_with(item)

    def test_fuzzy_effect(self):
        item = Obj(name="Compressor", is_loadable=True)
        browser = Mock(hotswap_target=None)
        browser.audio_effects.children = [item]
        execute(self.song, browser, dict(op="effect", name="Compresor", target=[0,"Bass"]), Obj)
        browser.load_item.assert_called_once_with(item)
        self.assertEqual(plan(None, "Add re verb.", {}, []), [dict(op="effect", name="Reverb")])

    def test_fuzzy_ties_and_numbers(self):
        with self.assertRaisesRegex(ValueError, "clarify"):
            closest(["Deep Bass A", "Deep Bass B"], "Deep Bass C", "instrument")
        self.assertIsNone(closest(["808 Core Kit"], "909 Core Kit", "instrument"))
        self.assertEqual(closest(["EQ Eight", "EQ Eight Pro"], "EQ Eight", "effect"), "EQ Eight")

    def test_bass_vocabulary(self):
        self.assertEqual(music_words("base, baseline, base drum, database, baseball"),
                         "bass, bassline, bass drum, database, baseball")

    def test_knob(self):
        p = Obj(name="Mix", min=0, max=1)
        self.track.devices = [Obj(name="Delay", parameters=[p])]
        execute(self.song, None, dict(op="set", device="Delay", param="Mix",
                                      percent=30, target=[0,"Bass"]), Obj)
        self.assertEqual(p.value, .3)

    def test_expiry(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(TimeoutError):
                live(self.clip, Path(folder), .01)
            self.assertFalse(list(Path(folder).iterdir()))

    def test_locked_reply_does_not_repeat_creation(self):
        with patch("studio.publish") as send, patch.object(Path, "read_text", side_effect=[
                PermissionError(), '{"result":[5,"Drums"]}']), patch.object(
                Path, "unlink", side_effect=[PermissionError(), None, None]):
            self.assertEqual(live(dict(op="create", kind="midi", name="Drums")), [5, "Drums"])
            send.assert_called_once()

    def test_cleanup_cannot_mask_live_result_or_error(self):
        with patch("studio.publish"), patch("studio.time.sleep"), patch("studio.print"), \
                patch.object(Path, "unlink", side_effect=PermissionError()), \
                patch.object(Path, "read_text", side_effect=['{"result":"Loaded"}', '{"error":"busy"}']):
            self.assertEqual(live(self.clip), "Loaded")
            with self.assertRaisesRegex(ValueError, "busy"):
                live(self.clip)

    def test_unreadable_reply_times_out_without_resend(self):
        with patch("studio.publish") as send, patch.object(Path, "read_text", side_effect=PermissionError()):
            with self.assertRaisesRegex(TimeoutError, "may have run"):
                live(self.clip, timeout=.01)
            send.assert_called_once()


class SessionTests(unittest.TestCase):
    def test_two_leg_walk(self):
        command = ("Create a bassline with 8th notes that walks up the scale for 2 bars "
                   "and walks down the scale for the next 2 bars.")
        state = self.send(dict(op="state"))
        actions = plan(None, command, state, [], docs=None)
        self.perform(actions)
        slot = self.song.tracks[0].clip_slots[0]
        slot.create_clip.assert_called_once_with(16)
        notes = slot.clip.add_new_notes.call_args.args[0]
        self.assertEqual([n.start_time for n in notes], [i / 2 for i in range(32)])
        self.assertEqual(notes[-1].start_time + notes[-1].duration, 16)
        pitches = [n.pitch for n in notes]
        self.assertEqual(pitches[:16], sorted(set(pitches)))
        self.assertEqual(pitches[16:], pitches[:16][::-1])
        self.assertEqual(pitches[0], 36)
        slot.fire.assert_called_once()

    def test_walk_with_key_and_meter(self):
        command = "Write a bass line in D minor with eighth notes up for two bars then down for two bars"
        clip, = plan(None, command, {"bar": 3}, [])
        self.assertEqual(clip["beats"], 12)
        self.assertEqual(len(clip["notes"]), 24)
        self.assertEqual([n[0] for n in clip["notes"][:8]], [38,40,41,43,45,46,48,50])

    def test_compound_walk_request_keeps_other_instructions(self):
        planner = Mock()
        planner.generate.return_value = {"actions": demo()}
        plan(planner, "Create a bassline with eighth notes up for 2 bars then down for 2 bars "
             "and add reverb", {"bar": 4}, [])
        planner.generate.assert_called_once()

    def setUp(self):
        live_types = patch.dict("sys.modules", Live=Obj(Device=Obj(DeviceType=Obj(instrument=1))))
        live_types.start()
        self.addCleanup(live_types.stop)
        self.song = Obj(tracks=[], view=Obj(), tempo=120, signature_numerator=4,
                        signature_denominator=4)

        def append(midi):
            track = Obj(name="New", devices=[], has_midi_input=midi,
                        clip_slots=[Mock(has_clip=False)])
            self.song.tracks.append(track)
            self.song.view.selected_track = track

        self.song.create_midi_track = lambda index: append(True)
        self.song.create_audio_track = lambda index: append(False)
        append(True)
        self.library = Library()

        def preset(name):
            return Obj(name=name, is_loadable=True, is_folder=False, children=[])

        def load(item):
            devices = self.song.view.selected_track.devices
            if self.browser.hotswap_target is not None:
                i = devices.index(self.browser.hotswap_target)
                devices[i] = Obj(name=item.name.rsplit(".", 1)[0], parameters=[], type=1)
            else:
                devices.append(Obj(name=item.name, parameters=[], type=1))

        rack = preset("Instrument Rack")
        rack.children = [preset("Abel Bass.adg"), preset("Grand Piano.adg"), preset("Hit.wav")]
        rack.children.append(preset("Upright Bass.adv"))
        self.browser = Obj(instruments=Obj(children=[rack]), hotswap_target=None,
                           drums=Obj(children=[preset("808 Core Kit.adg")]), load_item=load)
        self.library.poll(self.browser)
        while self.library.scan is not None:
            self.library.tick()
        live_mock = patch("studio.live", self.send)
        live_mock.start()
        self.addCleanup(live_mock.stop)
        silence = patch("studio.print")
        silence.start()
        self.addCleanup(silence.stop)

    def send(self, action):
        return execute(self.song, self.browser, action, Obj, self.library)

    def perform(self, actions):
        run_actions(actions, self.send(dict(op="state")), "test", [])

    def test_demo(self):
        self.perform(demo())
        self.assertEqual(self.song.tempo, 95)
        self.assertEqual([t.name for t in self.song.tracks], ["New", "Bass", "Drums", "Keys"])
        self.assertEqual([t.devices[0].name for t in self.song.tracks[1:]],
                         ["Abel Bass.adg", "808 Core Kit.adg", "Grand Piano.adg"])
        for track in self.song.tracks[1:]:
            slot = track.clip_slots[0]
            slot.create_clip.assert_called_once_with(16)
            slot.clip.add_new_notes.assert_called_once()
            slot.fire.assert_called_once()

    def test_replace_and_restore(self):
        track = self.song.tracks[0]
        effect = Obj(name="Reverb", parameters=[], type=2)
        midi = Obj(name="Chord", parameters=[], type=0)
        track.devices = [midi, Obj(name="Abel Bass", parameters=[], type=1), effect]
        state = self.send(dict(op="state"))
        self.perform(plan(None, "Apply an acoustic bass instrument.", state, []))
        self.assertEqual(track.devices[1].name, "Upright Bass")
        self.assertIsNone(self.browser.hotswap_target)
        self.perform([local_action("/undo")])
        self.assertEqual(track.devices[1].name, "Abel Bass")
        self.assertIs(track.devices[0], midi)
        self.assertIs(track.devices[2], effect)
        track.clip_slots[0].create_clip.assert_not_called()
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.perform([local_action("/undo")])

    def test_audition(self):
        self.browser.preview_item = Mock()
        self.browser.stop_preview = Mock()
        self.perform([local_action("/audition Upright Bass"), local_action("/endpreview")])
        self.browser.preview_item.assert_called_once_with(self.library.items["Upright Bass.adv"])
        self.browser.stop_preview.assert_called_once()
        self.assertFalse(self.song.tracks[0].devices)

    def test_spoken_auditions(self):
        self.browser.preview_item = Mock()
        for text in ("Audition able base.", "Audition Able Bass", "Audition, Abel Bass.",
                     "Audition abell bass", "Audition Abel bas"):
            with self.subTest(text=text):
                self.browser.preview_item.reset_mock()
                self.perform(plan(None, text, {}, []))
                self.browser.preview_item.assert_called_once_with(self.library.items["Abel Bass.adg"])

    def test_no_overwrite_after_manual_change(self):
        track = self.song.tracks[0]
        track.devices = [Obj(name="Abel Bass", parameters=[], type=1)]
        self.perform([local_action("/replace Upright Bass")])
        track.devices[0].name = "Other"
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.perform([local_action("/undo")])

    def test_failed_swap(self):
        self.song.tracks[0].devices = [Obj(name="Abel Bass", parameters=[], type=1)]
        self.browser.load_item = Mock(side_effect=RuntimeError("Unavailable"))
        with self.assertRaises(RuntimeError):
            self.perform([local_action("/replace Upright Bass")])
        self.assertIsNone(self.browser.hotswap_target)
        self.assertFalse(self.library.previous)

    def test_planned_arrangement(self):
        client = Mock()
        client.generate.return_value = {"actions": demo()}
        state = self.send(dict(op="state"))
        actions = plan(client, "Make bass, drums and keys at 95 BPM", state, [])
        self.assertEqual(len(actions), 10)
        self.perform(actions)
        self.assertEqual(len(self.song.tracks), 4)

    def test_complete_setup_before_execution(self):
        planner = Mock()
        planner.generate.side_effect = [
            {"actions": [a for a in demo() if a["op"] != "clip"]},
            {"actions": [a for a in demo() if a["op"] == "clip"]}]
        state = self.send(dict(op="state"))
        command = "Build a 4-bar groove on separate tracks"
        actions = plan(planner, command, state, [])
        self.assertEqual(actions, demo())
        self.assertEqual(self.song.tempo, 120)
        self.assertEqual(len(self.song.tracks), 1)

    def test_reject_incomplete_composition(self):
        planner = Mock()
        planner.generate.side_effect = [
            {"actions": [a for a in demo() if a["op"] != "clip"]},
            {"actions": [dict(op="play")]}]
        with self.assertRaisesRegex(ValueError, "left out"):
            plan(planner, "Build a groove on separate tracks", self.send(dict(op="state")), [])

    def test_grouped_clips_and_misheard_tracks(self):
        command = "Build a 4-bar groove. Create separate traps for bass, drums and keys."
        self.assertIn("separate tracks", normalize_command(command))
        self.assertEqual(normalize_command("Make a trap beat"), "Make a trap beat")
        setup = [a for a in demo() if a["op"] != "clip"]
        clips = [a for a in demo() if a["op"] == "clip"]
        planner = Mock()
        planner.generate.side_effect = [{"actions": setup + clips[::-1]}, {"actions": clips}]
        state = self.send(dict(op="state"))
        actions = plan(planner, command, state, [])
        self.assertEqual(actions, demo())
        run_actions(actions, state, command, [])
        for track, clip in zip(self.song.tracks[1:], clips):
            slot = track.clip_slots[0]
            slot.fire.assert_called_once()
            notes = slot.clip.add_new_notes.call_args.args[0]
            self.assertEqual([n.pitch for n in notes], [n[0] for n in clip["notes"]])

    def test_duplicate_clip_targets_fail_before_adding_tracks(self):
        actions = demo()
        actions.append(actions[-1])
        with self.assertRaisesRegex(ValueError, "Multiple clips"):
            self.perform(actions)
        self.assertEqual(self.song.tempo, 120)
        self.assertEqual(len(self.song.tracks), 1)

    def test_four_bars_not_four_beats(self):
        actions = demo()
        for action in actions:
            if action["op"] == "clip":
                action.update(beats=4, notes=[[40, 0, .5, 60]])
        planner = Mock()
        planner.generate.return_value = dict(actions=actions)
        with patch("studio.print"):
            planned = plan(planner, "Build a 4-bar groove on separate tracks",
                           self.send(dict(op="state")), [])
        for clip in planned[3::3]:
            self.assertEqual(clip["beats"], 16)
            self.assertEqual([n[1] for n in clip["notes"]], [0, 4, 8, 12])

    def test_single_clip_after_loading(self):
        actions = demo()[1:4]
        self.perform(actions)
        self.song.tracks[0].clip_slots[0].fire.assert_not_called()
        self.song.tracks[1].clip_slots[0].fire.assert_called_once()

    def test_hot_swap(self):
        self.browser.hotswap_target = object()
        with self.assertRaisesRegex(ValueError, "Hot-Swap"):
            self.perform([local_action("/instrument Abel Bass")])
        self.assertFalse(self.song.view.selected_track.devices)

    def test_refresh(self):
        self.browser.drums.children.clear()
        self.assertIsNone(self.send(dict(op="catalog", refresh=True)))
        while self.library.scan is not None:
            self.library.tick()
        self.assertNotIn("808 Core Kit.adg", self.send(dict(op="catalog")))

    def test_audio_and_selection(self):
        self.perform([local_action(s) for s in ("/audio Lead Vox", "/rename Vocals",
                                                "/select 1", "/select Vocals")])
        self.assertFalse(self.song.view.selected_track.has_midi_input)
        with self.assertRaises(ValueError):
            self.perform([local_action("/instrument Grand Piano")])

    def test_missing_preset_preflight(self):
        del self.library.items["Grand Piano.adg"]
        with self.assertRaisesRegex(ValueError, "Grand Piano"):
            self.perform(demo())
        self.assertEqual(len(self.song.tracks), 1)
        self.assertEqual(self.song.tempo, 120)

    def test_separate_tracks_never_reuses_existing_bass(self):
        self.song.tracks[0].name = "Bass"
        state = self.send(dict(op="state"))
        actions = [local_action("/tempo 85"), local_action("/select Bass"),
                   local_action("/instrument Abel Bass")]
        with self.assertRaisesRegex(ValueError, "existing track"):
            run_actions(actions, state, "Create separate tracks for drums, bass, and piano", [])
        self.assertEqual(self.song.tempo, 120)
        self.assertFalse(self.song.tracks[0].devices)

    def test_occupied_track_before_tempo_change(self):
        self.perform([local_action("/instrument Abel Bass")])
        with self.assertRaisesRegex(ValueError, "empty MIDI"):
            self.perform([local_action("/tempo 85"), local_action("/instrument Grand Piano")])
        self.assertEqual(self.song.tempo, 120)

    def test_invalid_last_part_before_any_edits(self):
        actions = demo()
        actions[-1]["notes"][-1][1] = 16
        with self.assertRaisesRegex(ValueError, "outside"):
            self.perform(actions)
        self.assertEqual(self.song.tempo, 120)
        self.assertEqual(len(self.song.tracks), 1)

    def test_search(self):
        names = self.send(dict(op="catalog"))
        self.assertNotIn("Hit.wav", names)
        self.assertEqual(resolve(names, "808 kit"), "808 Core Kit.adg")
        with self.assertRaises(ValueError):
            resolve(["Deep Bass", "Soft Bass"], "bass")

    def test_keep_existing_instrument(self):
        self.perform([local_action("/instrument Abel Bass")])
        with self.assertRaisesRegex(ValueError, "empty MIDI"):
            self.perform([local_action("/instrument Grand Piano")])

    def test_duplicate_tracks(self):
        self.perform([local_action("/midi New")])
        with self.assertRaisesRegex(ValueError, "number"):
            self.perform([local_action("/select New")])

    def test_changed_selection_during_load(self):
        def change(item):
            self.song.view.selected_track = self.song.tracks[0]
        self.browser.load_item = change
        with self.assertRaisesRegex(ValueError, "Selection changed"):
            self.perform(demo())
        self.song.tracks[0].clip_slots[0].create_clip.assert_not_called()
