import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import numpy as np

from Abletonius import Refinement
from alignment import accents, align
from refinement import Session, proposals
from music import spoken_command
from note_matching import edits, targets


def metrics(score, correlation=.75, peak=-5):
    return dict(score=score, error=score, bands=[-2, 6, -1, -3], width=.12,
                crest=5, correlation=correlation, peak=peak)


class ListeningTests(unittest.TestCase):
    def test_pitch_and_onset_evidence(self):
        t = np.arange(44100)/44100
        x = np.sin(2*np.pi*110*t)
        notes = [[46, 0, 1, 70], [45, 1, 1, 70]]
        evidence = targets(np.stack([x,x]), notes, 120, "Bass")
        self.assertEqual(edits(evidence, [[70,.1,46,.9,0],[70,1,45,1,1]]),
                         {"0": [-1, -.1, 0]})
        self.assertEqual(edits(evidence, [[70,0,57,1,0],[70,1,57,1,1]], 12), {})
        chord = targets(np.stack([x,x]), [[45,0,1,70],[49,0,1,70]], 120, "Harmony")
        self.assertTrue(all(row[0] is None for row in chord))

    def test_drums_preserve_pad_and_avoid_overlap(self):
        evidence = [[None,0,42,0,1], [None,.96,42,1,1]]
        changes = edits(evidence, [[80,0,65,1,0],[80,1,65,1,1]], drums=True)
        self.assertEqual(changes["1"], [0,-.04,0])
        self.assertAlmostEqual(changes["0"][2], .0401)

    @patch("refinement.time.sleep")
    @patch("refinement.assess")
    @patch("refinement.record")
    def test_compare_auditions_and_reuse_tracks(self, record, assess, sleep):
        live = Mock(return_value={"Bass": ["level"], "Harmony": ["level"]})
        session = Session(Obj(beats=4, bpm=120), "abc", live)
        session.alternatives = {role: [{}, {"name": role+" B"}] for role in ("Bass", "Harmony")}
        session.corrections = {"Bass": {"0": [-1, 0, 0]}}
        record.return_value = (None, 44100, "speaker")
        assess.side_effect = [metrics(n) for n in (20, 18, 15, 19)]
        prepare = Mock(return_value=True)
        session.run(None, 3, prepare=prepare)
        self.assertEqual(prepare.call_count, 2)
        self.assertEqual(session.best, 2)
        self.assertEqual(session.passes[2][0]["Bass"], {"notes": {"0": [-1,0,0]}, "alternate": 1})
        live.return_value["Alt Harmony"] = ["level"]
        assess.side_effect = [metrics(15), metrics(13)]
        session.run(None, 1, prepare=prepare)
        self.assertEqual(prepare.call_count, 2)

    def test_resume_settings_without_audio(self):
        self.assertEqual(spoken_command("Slash refine pass two."), "/refine pass 2")
        sketch = Obj(bpm=120, beats=4, mix={}, pattern=np.ones((5, 100)), low_peak=55)
        with TemporaryDirectory() as folder:
            path = Path(folder)/"latest.json"
            live = Mock()
            original = Session(sketch, "same-live-set", live, path)
            original.passes = [({}, metrics(12)), ({"Bass": {"level": -1}}, metrics(11.9))]
            original.best = 1
            original.save()
            restored = Session.resume(path, live)
            self.assertIsInstance(restored.sketch.pattern, np.ndarray)
            np.testing.assert_array_equal(restored.sketch.pattern, sketch.pattern)
            restored.restore("best")
            live.assert_called_with(dict(op="refine_apply", token="same-live-set",
                                         changes={"Bass": {"level": -1}}, play=False))
            live.side_effect = ValueError("Different set")
            with self.assertRaisesRegex(ValueError, "Different set"):
                Session.resume(path, live)

    def test_capture_lag(self):
        rate = 16000
        y = np.random.default_rng(4).normal(0, .04, (rate*3, 2))
        y[::1800] *= 10
        delayed = np.pad(y, ((4800, 1200), (0, 0)))
        passage, lag, score = align(accents(y, rate), delayed, rate, 3)
        self.assertAlmostEqual(lag, .3, places=2)
        self.assertGreater(score, .9)
        np.testing.assert_allclose(passage, y)
        with self.assertRaises(ValueError):
            align(accents(y, rate), np.zeros_like(delayed), rate, 3)

    def test_bounded_deltas(self):
        opts = dict(Drums=["level", "compression", "hats", "high"], Harmony=["width", "brightness"])
        base = {"Drums": {"hats": 11, "high": 3}}
        candidate = next(proposals(metrics(10), opts, base))
        self.assertEqual(candidate["Drums"], {"hats": 12, "high": 3})
        self.assertEqual(base["Drums"]["hats"], 11)

    @patch("refinement.time.sleep")
    @patch("refinement.assess")
    @patch("refinement.record")
    def test_keep_best_restore_and_interrupt(self, record, assess, sleep):
        live = Mock(return_value={"Drums": ["hats", "level"], "Bass": ["level"]})
        session = Session(Obj(beats=8, bpm=120), "abc", live)
        def capture(output, seconds, trigger):
            trigger()
            return None, 48000, "speaker"
        record.side_effect = capture
        assess.side_effect = [metrics(14), metrics(11), metrics(9, .4), metrics(6, peak=-.1)]
        session.run(None, 6)
        self.assertEqual(session.best, 1)
        self.assertEqual(len(session.passes), 4)
        self.assertEqual(live.call_args.args[0]["changes"], session.passes[1][0])
        session.restore("original")
        self.assertEqual(live.call_args.args[0]["changes"], {})
        with self.assertRaises(ValueError):
            session.restore("99")
        record.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            session.run(None)
        self.assertEqual(live.call_args.args[0]["changes"], session.passes[1][0])
        self.assertFalse(live.call_args.args[0]["play"])

    def test_bridge_preserves_manual_changes(self):
        note = Obj(note_id=2, velocity=70, start_time=.5, pitch=42, duration=.1)
        clip = Obj(loop_start=0, loop_end=4, get_notes_extended=lambda *a: [note],
                   is_recording=False, apply_note_modifications=Mock())
        slot = Obj(clip=clip, has_clip=True, fire=Mock())
        volume = Obj(value=.5, str_for_value=lambda v: "-12 dB")
        track = Obj(name="Ref Drums", devices=[], mute=False, solo=False,
                    mixer_device=Obj(volume=volume))
        song = Obj(tracks=[track], tempo=120, stop_playing=Mock(), stop_all_clips=Mock(),
                   metronome=False, session_record=False, record_mode=False)
        with patch("Abletonius.drum_map", return_value={"42": 42}):
            ref = Refinement(song, "abc", [{"target": [0, track.name]}], [slot])
        action = dict(op="refine_apply", changes={"Drums": {"hats": 6}}, play=True)
        ref.run(song, action)
        ref.run(song, action)
        self.assertEqual(note.velocity, 76)
        ref.run(song, dict(op="refine_apply", changes={}))
        self.assertEqual(note.velocity, 70)
        note.velocity = 85
        with self.assertRaises(ValueError):
            ref.run(song, action)
        self.assertEqual(note.velocity, 85)
