import unittest
from types import SimpleNamespace as Obj
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import numpy as np

from Abletonius import drum_map, map_drums, set_gain, probe_action, Library
from acoustic import (describe, ranked, match, analyze_probe, calibrate, PADS, database,
                      index_sounds, index_status, impulse_preset, instrument_roles)
from evaluate_reference import aligned, accents, SECONDS
from music import spoken_command


def pad(note, name, muted=False):
    return Obj(note=note, name=name, chains=[Obj(devices=[1], mute=muted, name=name)], mute=False)


class AcousticTests(unittest.TestCase):
    @patch("acoustic.categories", return_value={"FX": "Effects", "Long": "Pad", "Short": "Synth Keys"})
    def test_match_short_harmony(self, categories):
        target = dict(spectrum=[.4, .6], width=.3, crest=9, short_articulation=True)
        entries = {k: dict(target, name=k, role="Harmony") for k in categories()}
        self.assertEqual([e["name"] for e in ranked("Harmony", target, entries)], ["Short", "Long"])

    def test_library_categories_and_wrapped_impulse(self):
        with tempfile.TemporaryDirectory() as root, patch.dict("os.environ", ProgramData=root):
            folder = Path(root)/"Ableton/Live 12 Intro/Resources/Core Library"
            for path in ["Devices/Instruments/Impulse/Percussion 1.adg", "Racks/Drum Racks/Electronic/Clicks.adg",
                         "Racks/Instrument Racks/Bass/Simple.adg", "Racks/Instrument Racks/Synth Lead/Laser.adg"]:
                (folder/path).parent.mkdir(exist_ok=True, parents=True)
                (folder/path).touch()
            names = ["Percussion 1.adg", "Clicks.adg", "Simple.adg", "Laser.adg"]
            self.assertEqual([role for role, _ in instrument_roles(names)], ["Drums","Drums","Bass","Lead"])
            self.assertTrue(impulse_preset(names[0]))
            self.assertFalse(impulse_preset(names[1]))

    def test_bulk_resume_duplicates_and_failure(self):
        names = ["Drift", "Instrument Rack", "Flutter Pad.adv", "Flutter Pad.adg", "Bad.adg"]
        def probe(live, preset, role, selected, **kwargs):
            if preset == "Bad.adg":
                raise ValueError("Silent")
            return dict(name=preset, role=role)
        with tempfile.TemporaryDirectory() as root, patch.dict("os.environ", ProgramData=root), \
                patch("acoustic.calibrate", side_effect=probe) as measure:
            path = Path(root)/"index.json"
            live = Mock(return_value=dict(acoustic_version=1))
            index_sounds(live, names, None, "all", path)
            self.assertEqual({e["name"] for e in database(path).values()}, set(names)-{"Instrument Rack", "Bad.adg"})
            self.assertIn("3/4 measured", index_status(path))
            measure.reset_mock()
            index_sounds(live, names, None, "all", path)
            measure.assert_called_once_with(live, "Bad.adg", "Harmony", None, allow_partial=True)

    def test_partial_kit_excluded_from_matching(self):
        entries = {"kit": dict(name="Kit", role="Drums", pads={"36": 40})}
        self.assertEqual(ranked("Drums", {}, entries), [])

    def test_held_note_retry(self):
        with tempfile.TemporaryDirectory() as root, patch.dict("os.environ", ProgramData=root), \
                patch("acoustic.calibrate", side_effect=[ValueError("Silent calibration."),
                      dict(name="Slow.adg", role="Harmony", probe="sustained")]) as probe:
            path = Path(root)/"index.json"
            index_sounds(Mock(return_value=dict(acoustic_version=1)), ["Slow.adg"], None, "all", path)
            self.assertTrue(probe.call_args.kwargs["sustained"])
            self.assertEqual(database(path)["slow"]["probe"], "sustained")

    def test_spoken_commands(self):
        self.assertEqual(spoken_command("Slash check mix."), "/checkmix")
        self.assertEqual(spoken_command("Slash index sounds Bass Abel Bass."), "/indexsounds Bass Abel Bass")

    def test_routing_uses_loaded_unmuted_pads_and_rejects_missing(self):
        rack = Obj(can_have_drum_pads=True, drum_pads=[
            pad(35, "Kick"), pad(36, "Kick", True), pad(40, "Snare"),
            pad(44, "Closed Hat"), pad(49, "Open Hi-Hat")])
        t = Obj(devices=[rack])
        self.assertEqual(drum_map(t), {"36": 35, "38": 40, "42": 44, "46": 49})
        self.assertEqual(map_drums(t, [[38, .25, .1, 90]]), [[40, .25, .1, 90]])
        rack.drum_pads[0].chains.clear()
        with self.assertRaises(ValueError):
            map_drums(t, [[36, .25, .1, 65]])

    def test_gain_uses_live_display_and_rejects_boost(self):
        volume = Obj(min=0, max=1, str_for_value=lambda v: f"{60*v-54:.2f} dB")
        track = Obj(mixer_device=Obj(volume=volume))
        set_gain(track, -12)
        self.assertAlmostEqual(volume.value, .7, places=3)
        with self.assertRaises(ValueError):
            set_gain(track, 1)

    def test_missing_hit_and_silence(self):
        audio = np.zeros((48000, 2), dtype=np.float32)
        with self.assertRaises(ValueError):
            analyze_probe(audio, 24000, "Drums")
        for i in range(3):
            audio[12000*i:12000*i+1000] = .1
        with self.assertRaises(ValueError):
            analyze_probe(audio, 24000, "Drums")

    def test_ranking_and_staging(self):
        t = np.arange(48000)/24000
        def tone(hz, volume):
            return describe((volume*np.sin(2*np.pi*hz*t))[:, None], 24000)
        source = dict(tone(60, .15), beats=4)
        db = {"deep": dict(tone(60, .025), role="Bass", name="Deep"),
              "reed": dict(tone(460, .10), role="Bass", name="Reed"),
              "keys": dict(tone(460, .10), role="Harmony", name="Keys")}
        self.assertEqual(ranked("Bass", source, db)[0]["name"], "Deep")
        self.assertEqual(ranked("Bass", source, db, {"reed"})[0]["name"], "Reed")
        parts = [((role, [], None), [[40, 0., 2., 88]]) for role in ("Bass", "Harmony")]
        result, levels, chosen = match(parts, {"Bass": source, "Harmony": source}, db, 2)
        self.assertEqual(result[0][0][1], ["Deep", "Reed"])
        self.assertAlmostEqual(levels["Bass"]-levels["Harmony"], 12., delta=.2)
        self.assertLessEqual(max(levels.values()), 0)

    def test_quiet_hat_compensation_preserves_original_notes(self):
        feats = dict(spectrum=[1], width=0, crest=8, rms=-25, peak=-17, hits={"36": -15, "42": -22})
        entry = dict(feats, name="Kit", role="Drums", hits={"36": -20, "42": -39},
                     pads={str(k): k for k in PADS})
        notes = [[42, 0., .1, 45], [42, .5, .1, 55]]
        result, _, _ = match([(("Drums", [], None), notes)], {"Drums": feats}, {"kit": entry}, 2)
        self.assertEqual(notes[0][3], 45)
        self.assertGreater(result[0][1][0][3], 45)
        self.assertLess(result[0][1][0][3], result[0][1][1][3])

    def test_cleanup_on_load_failure(self):
        bridge = Mock(side_effect=[[4, "Calibration"], ValueError("load failed"), "done"])
        with self.assertRaisesRegex(ValueError, "load failed"):
            calibrate(bridge, "Kit", "Drums", None)
        self.assertEqual(bridge.call_args.args[0]["op"], "probe_end")
        self.assertEqual(bridge.call_args.args[0]["token"], bridge.call_args_list[0].args[0]["token"])

    def test_never_delete_unknown_track(self):
        song = Mock()
        with self.assertRaises(ValueError):
            probe_action(song, dict(op="probe_end", token="unknown"), Library(), None)
        song.delete_track.assert_not_called()

    def test_align_longer_export(self):
        r = 16000
        rng = np.random.default_rng(24)
        audio = rng.normal(size=(round(SECONDS*r), 2)).astype(np.float32)
        padded = np.pad(audio, ((r, 3*r), (0, 0)))
        matched = aligned(accents(audio, r), padded, r)
        np.testing.assert_array_equal(matched, audio)
        with self.assertRaises(ValueError):
            aligned(accents(audio, r), audio[:r], r)
