import unittest
from unittest.mock import Mock, patch
import numpy as np
from reference import Sketch, capture_reference, grid, rhythm, tempo, transcribe
from phrasing import phrase, bass_register, sung_notes, refine_tones, smooth_grid
from studio import main, prepare_clip, check_targets
from personalization import Profile


class PhrasingTests(unittest.TestCase):
    def test_held_bass_and_rest(self):
        t = np.arange(44100)/44100
        x = np.sin(2*np.pi*55*t)
        x[(t > .4) & (t < .6)] = 0
        fragments = [[33, i/10, .1, 70] for i in range(10)]
        notes = refine_tones(np.array([x, -x]), "bass", fragments, 0, 120, 2)
        self.assertEqual([n[0] for n in notes], [33, 33])
        self.assertAlmostEqual(notes[0][2], .4, delta=.05)
        self.assertAlmostEqual(notes[1][1], .6, delta=.05)

    def test_preserve_chord(self):
        t = np.arange(44100)/44100
        x = sum(np.sin(2*np.pi*f*t) for f in (220, 277, 330))
        chord = [[k, 0, 1, 72] for k in (57, 61, 64)]
        self.assertEqual(refine_tones(np.stack([x,x]), "other", chord, 0, 120, 2), chord)

    def test_merge_by_voice_keep_new_attack(self):
        notes = [[60, 0, .25, 70], [64, 0, 1, 70], [60, .25, .5, 70], [60, .75, .25, 90]]
        self.assertEqual(smooth_grid(notes, 120, 1, False),
                         [[60, 0, .75, 70], notes[1], notes[3]])


def fixture(seconds=8, bpm=120):
    """Original synthetic test passage with a kick, backbeat, bass and triads."""
    t = np.arange(int(44100*seconds)) / 44100
    beat = t * bpm/60
    rng = np.random.default_rng(23)
    phase = beat % 2 * 60/bpm
    kick = np.sin(2*np.pi*(53*phase - 2*np.exp(-50*phase))) * np.exp(-14*phase)
    snare = rng.normal(size=len(t)) * np.exp(-22*((beat-1) % 2)*60/bpm)
    hats = np.diff(rng.normal(size=len(t)+1)) * np.exp(-110*(beat % .5)*60/bpm)
    drums = .45*kick + .14*snare + .05*hats
    root = np.array([36, 33, 29, 31])[beat.astype(int)//4 % 4]
    def wave(midi):
        return np.sin(2*np.pi*440*2**((midi-69)/12)*t)
    bass = (.24*wave(root)+.07*wave(root+12))*np.exp(-1.9*(beat % 1))
    keys = sum(wave(root+offset) for offset in (24, 28-(root==33), 31))*.053*np.exp(-.55*(beat % 2))
    return np.stack([drums+bass+keys, drums+bass+keys*.77], axis=1).astype(np.float32)


class ReferenceTests(unittest.TestCase):
    def test_two_step_across_tempos_and_pickup(self):
        for bpm in (164, 174, 180):
            hits = [[36, .05, .1, 82]]
            for bar in range(9):
                for pos, key in [(0, 36), (1, 38), (2.5, 36), (3, 38)]:
                    hits.append([key, .4+(bar*4+pos)*60/bpm, .1, 90])
            choice = phrase(hits, bpm//2, 15)
            self.assertEqual((choice.bpm, choice.bars), (bpm, 8))
            self.assertAlmostEqual(choice.start, .4, delta=.01)
            self.assertEqual(phrase(hits, bpm//2, 15, bpm//2).bpm, bpm//2)

    def test_slow_backbeat_and_ambiguous_pulse(self):
        hits = [[k, (bar*4+pos)*60/87, .1, 90] for bar in range(5)
                for k, pos in [(36, 0), (38, 1), (36, 2), (38, 3)]]
        for events in (hits, []):
            result = phrase(events, 87, 16)
            self.assertEqual((result.bpm, result.bars), (87, 4))
        self.assertEqual(phrase([], 174, 8).bpm, 174)

    def test_bass_octave_and_preset_fallback(self):
        t = np.arange(44100)/44100
        for hz, original, expected in [(55, 45, 33), (110, 33, 45), (55, 33, 33)]:
            x = np.tile(np.sin(2*np.pi*hz*t), (2, 1))
            notes = bass_register(x, [[original, 0, .5, 80]])
            self.assertEqual(notes[0][0], expected)
        sketch = Sketch(87, 4, [(("Bass", ["Sub Sub Bass", "Abel Bass"], None), notes)])
        for preset, expected in [("Sub Sub Bass", 45), ("Abel Bass", 33)]:
            self.assertEqual(sketch.actions([preset], [])[-1]["notes"][0][0], expected)
        self.assertEqual(notes[0][0], 33)

    def test_sung_and_spoken_fragments(self):
        fragments = [[51, 0, .12, 74], [65, 1, .15, 70], [74, 3, .1, 62]]
        self.assertEqual(sung_notes(fragments), [])
        melody = [[60, 0, .4, 80], [62, .5, .33, 78], [64, 1, .5, 80]]
        self.assertEqual(sung_notes(melody), melody)

    def test_subdivisions_and_groove(self):
        result = grid([[42, .01, .04, 75], [42, .07, .04, 65]], 0, 120, 4, drums=True)
        self.assertEqual(len(result), 2)
        self.assertTrue(0 < result[0][1] < .02)
        self.assertTrue(.125 < result[1][1] < .14)

    def test_separate_output_and_tempo_override(self):
        audio = fixture(4)
        with patch("reference.record", return_value=(audio, 44100, "Beyond TV")) as record, \
                patch("reference.transcribe") as decode:
            capture_reference("4 seconds at 172 bpm", "Beyond TV")
            record.assert_called_once_with("Beyond TV", 4)
            decode.assert_called_once_with(audio, 44100, 172)
            with self.assertRaises(ValueError):
                capture_reference("60", None)
            record.assert_called_once()

    def test_rhythm(self):
        _, pulse = rhythm(fixture().T)
        self.assertAlmostEqual(tempo(pulse), 120, delta=1)
        with self.assertRaises(ValueError):
            tempo(np.zeros(800))

    def test_grid(self):
        notes = [[60, .25, .7, 75], [61, .25, 1, 90], [62, .75, 8, 85]]
        self.assertEqual(grid(notes, .25, 120, 4, True), [[61, 0, 1, 90], [62, 1, 3, 85]])

    def test_plan(self):
        data = fixture()
        stems = dict(drums=data.T, bass=data.T, other=data.T, vocals=data.T*.001)
        with patch("reference.separate", return_value=stems), \
                patch("reference.pitched", return_value=[[40, .1, .45, 80]]) as model:
            sketch = transcribe(data, 44100, 120)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(len(sketch.parts), 3)
        with self.assertRaises(ValueError):
            sketch.actions([], [])
        actions = sketch.actions(["Boom Bap Kit.adg", "Abel Bass.adg", "E-Piano Basic.adg"], ["Reverb"])
        check_targets(actions, dict(target=[0, "MIDI"], tracks=[dict(midi=True)], available_effects=["Reverb"]), "")
        clips = [prepare_clip(a) for a in actions if a["op"] == "clip"]
        self.assertEqual([c["beats"] for c in clips], [16, 16, 16])
        self.assertIn("set", [a["op"] for a in actions])

    def test_voice_review_then_apply_once(self):
        sketch = Sketch(98, 8, [(("Bass", ["Abel Bass"], None), [[39, 0., .5, 84]])])
        speech = ["Slash reference.", "Slash recreate.", "Slash recreate.", "Stop listening."]
        with patch("builtins.input", side_effect=["/listen", "/quit"]), \
                patch("studio.speech", side_effect=speech), patch("studio.run_actions") as run, \
                patch("studio.capture_reference", return_value=sketch) as capture, \
                patch("studio.live", return_value=dict(bar=4)) as bridge, \
                patch("studio.catalog", return_value=["Abel Bass.adg"]), \
                patch("studio.installed_effects", return_value=[]):
            main(Mock(), Mock(), profile=Profile(None))
        capture.assert_called_once()
        bridge.assert_called_once_with(dict(op="state"))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][0], dict(op="tempo", bpm=98))
