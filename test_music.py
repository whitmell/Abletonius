"""Musical contract tests and an in-memory Session clip for round trips."""
import copy
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from Abletonius import execute
from genres import STYLES, genre
from music import bassline, edit_notes, genre_parts, local_music, musical_request
from providers import validate_plan
from studio import main, plan, prepare_clip, run_actions, spoken_command
from personalization import Profile

STATE = dict(bar=4, target=[0, "Bass"], clip_readback=True)
FUNK = "Give me a funky, syncopated four-bar bass line in E Dorian"


class SpokenShortcutTests(unittest.TestCase):
    def test_listening_dispatch(self):
        speech = ["Slash keys.", "Slash groove, F minor, four, liquid, 172 BPM.",
                  "Slash keys G major four one drop.", "Stop listening."]
        with patch("studio.speech", side_effect=speech), patch("studio.plan") as planner, \
                patch("builtins.input", side_effect=["/listen", "/quit"]), \
                patch("studio.live", return_value=STATE), patch("studio.run_actions") as run:
            main(Mock(), Mock(), profile=Profile(None))
        planner.assert_not_called()
        self.assertEqual(run.call_count, 2)
        for call, cmd in zip(run.call_args_list, ["/groove f minor 4 liquid 172", "/keys g major 4 one-drop"]):
            self.assertEqual(call.args[0], genre_parts(local_music(cmd), STATE))

    def test_shortcuts(self):
        for phrase, expected in [
            ("Groove, F minor, 4, liquid, 172.", "/groove f minor 4 liquid 172"),
            ("/Keys B flat major four bars boom bap", "/keys bb major 4 boom-bap"),
            ("Slash, bass F sharp harmonic minor two walking", "/bass f# harmonic-minor 2 walking"),
            ("Slash drums C minor 4-bar low-fi", "/drums c minor 4 lo-fi"),
            ("Slash swing 60 percent bars two through four", "/swing 60 2-4"),
            ("Slash audition Abel Bass.", "/audition Abel Bass"),
            ("Slash end preview", "/endpreview"), ("Slash styles.", "/styles"),
        ]:
            self.assertEqual(spoken_command(phrase), expected)
        for phrase in ["Groove pool", "Build a liquid groove", "What does slash keys do?"]:
            self.assertEqual(spoken_command(phrase), phrase)
        with self.assertRaises(ValueError):
            spoken_command("Slash groove F minor four liquid then stop")


class CompositionTests(unittest.TestCase):
    def test_roadmap_phrase(self):
        clip, = plan(None, FUNK, STATE, [])
        self.assertEqual(prepare_clip(clip), clip)
        self.assertEqual(clip["beats"], 16)
        self.assertEqual(clip["notes"][0][0], 40)
        self.assertTrue(all(n[0] % 12 in (4,6,7,9,11,1,2) for n in clip["notes"]))
        self.assertTrue(any(n[0] % 12 == 1 for n in clip["notes"]))
        self.assertTrue(any(.7 < n[1]%1 < .8 for n in clip["notes"]))

    def test_model_intent(self):
        planner = Mock()
        intent = musical_request(FUNK)
        planner.generate.return_value = dict(actions=[intent])
        self.assertEqual(plan(planner, "Lay down a riff", STATE, []), [bassline(intent, STATE)])
        invalid = dict(intent, variation=-1)
        with self.assertRaises(ValueError):
            bassline(invalid, STATE)
        with self.assertRaises(ValueError):
            validate_plan(dict(actions=[dict(intent, notes=[])]))

    def test_controlled_variation(self):
        a = musical_request(FUNK)
        self.assertEqual(bassline(a, STATE), bassline(a, STATE))
        self.assertNotEqual(bassline(a, STATE), bassline(dict(a, seed=33), STATE))
        for name in ("humanization", "variation", "syncopation"):
            self.assertNotEqual(bassline(a, STATE), bassline(dict(a, **{name: 1}), STATE))

    def test_live_scale_and_meter(self):
        clip = bassline({}, dict(STATE, root_note=2, scale_mode=True, scale_name="Minor", bar=3))
        self.assertEqual(clip["beats"], 12)
        self.assertEqual(clip["notes"][0][0], 38)
        self.assertEqual(prepare_clip(clip), clip)

    def test_every_genre(self):
        fingerprints = set()
        for style in STYLES:
            with self.subTest(style=style):
                actions = genre_parts(local_music(f"/groove D minor 4 {style}"), STATE)
                clips = [a for a in actions if a["op"] == "clip"]
                self.assertEqual(len(clips), 3)
                self.assertEqual(sum(a["op"] == "create" for a in actions), 3)
                self.assertFalse(any(a["op"] == "tempo" for a in actions))
                for clip in clips:
                    self.assertEqual(prepare_clip(clip), clip)
                    self.assertEqual(clip["beats"], 16)
                    self.assertEqual({int(n[1]//4) for n in clip["notes"]}, {0,1,2,3})
                for part in clips[1:]:
                    self.assertTrue(all(n[0] % 12 in (2,4,5,7,9,10,0) for n in part["notes"]))
                fingerprints.add(str(clips))
        self.assertEqual(len(fingerprints), len(STYLES))

    def test_rhythmic_identity(self):
        for style, kicks in (("one-drop", [2]), ("rockers", [0,2]), ("steppers", [0,1,2,3]),
                             ("two-step", [0,2.5]), ("trap", [0,1.25,2.5,3.5])):
            drum, = genre_parts(local_music(f"/drums D minor 1 {style}"), STATE)
            self.assertEqual([n[1] for n in drum["notes"] if n[0]==36], kicks)
        self.assertEqual(genre("liquid drum & bass"), "liquid")
        self.assertEqual(genre("DnB"), "two-step")
        self.assertEqual(genre("lo-fi hip hop"), "lo-fi")
        self.assertEqual(genre("boom bap"), "boom-bap")

    def test_groove_vs_selected_part(self):
        groove = plan(None, "Build a four-bar drum and bass groove in E minor at 174 BPM", STATE, [])
        self.assertEqual(groove[0], dict(op="tempo", bpm=174))
        self.assertEqual(len(groove), 10)
        for prompt in ("Write a liquid DnB bassline", "Give me reggae keys", "Make a hip hop beat"):
            part, = plan(None, prompt, STATE, [])
            self.assertEqual(part["op"], "clip")

    def test_cli_and_followups(self):
        self.assertEqual(local_music("/swing 60 2-4"), musical_request("Swing bars two through four 60 percent"))
        self.assertEqual(local_music("/transpose 12 2"), musical_request("Keep the first bar and take the second up an octave"))
        self.assertEqual(local_music("/vary 4"), musical_request("Give me a variation of the fourth bar"))
        with self.assertRaises(ValueError):
            edit_notes(dict(notes=[], bar=4, beats=16), local_music("/vary 5"))

    def test_swing_keeps_loop_and_downbeats(self):
        source = dict(notes=[[40,0,.4,80],[42,.5,.4,78],[44,3.5,.5,85]], bar=4, beats=4)
        edits = edit_notes(source, local_music("/swing 65"))
        self.assertEqual([n[0] for n in edits], [1,2])
        self.assertAlmostEqual(edits[0][2], .65)
        self.assertAlmostEqual(edits[-1][2]+edits[-1][3], 4)


class Slot:
    def __init__(self, clip=None):
        self.clip = clip
        self.fire = Mock()

    @property
    def has_clip(self):
        return self.clip is not None

    def duplicate_clip_to(self, dest):
        assert dest.clip is None
        dest.clip = copy.deepcopy(self.clip)

    def delete_clip(self):
        self.clip = None


class Clip:
    name = "Bass"
    is_midi_clip = True
    is_recording = False
    loop_start = 2
    loop_end = 18
    signature_numerator = signature_denominator = 4

    def __init__(self):
        self.notes = [Obj(note_id=i, pitch=p, start_time=t+2, duration=d, velocity=v, probability=.8)
                      for i,(p,t,d,v) in enumerate(plan(None, FUNK, STATE, [])[0]["notes"])]

    def get_notes_extended(self, pitch, span, start, length):
        return [copy.copy(n) for n in self.notes if start <= n.start_time < start+length]

    def get_notes_by_id(self, ids):
        return [copy.copy(n) for n in self.notes if n.note_id in ids]

    def apply_note_modifications(self, notes):
        for n in notes:
            self.notes[n.note_id] = n


class ClipEditTests(unittest.TestCase):
    def setUp(self):
        self.src, self.dest = Slot(Clip()), Slot()
        track = Obj(name="Bass", clip_slots=[self.src,self.dest])
        self.song = Obj(tracks=[track], view=Obj(selected_track=track, highlighted_clip_slot=self.src))

    def send(self, action):
        return execute(self.song, None, action, None)

    def test_preserve_manual_edits(self):
        self.src.clip.notes[0].pitch = 49
        before = copy.deepcopy(self.src.clip.notes)
        with patch("studio.live", self.send), patch("studio.print"):
            run_actions([local_music("/vary 4")], STATE, "Vary bar four", [])
        self.assertEqual(self.src.clip.notes, before)
        self.assertEqual(self.dest.clip.notes[:21], before[:21])
        self.assertNotEqual(self.dest.clip.notes[21:], before[21:])
        self.assertTrue(all(n.probability == .8 for n in self.dest.clip.notes))
        self.assertIs(self.song.view.highlighted_clip_slot, self.dest)
        self.dest.fire.assert_called_once()

    def test_stale_source(self):
        source = self.send(dict(op="read_clip", target=STATE["target"]))
        self.src.clip.notes[1].velocity = 55
        with self.assertRaisesRegex(ValueError, "changed"):
            self.send(dict(op="edit_copy", target=STATE["target"], source=source,
                           changes=edit_notes(source, local_music("/vary 4"))))
        self.assertFalse(self.dest.has_clip)

    def test_failed_verification_discards_only_new_copy(self):
        with patch.object(Clip, "apply_note_modifications"), patch("studio.live", self.send):
            with self.assertRaisesRegex(ValueError, "Original preserved"):
                run_actions([local_music("/vary 4")], STATE, "test", [])
        self.assertTrue(self.src.has_clip)
        self.assertFalse(self.dest.has_clip)

    def test_no_overwrite(self):
        self.dest.clip = Clip()
        with patch("studio.live", self.send), self.assertRaisesRegex(ValueError, "empty"):
            run_actions([local_music("/vary 4")], STATE, "test", [])
        self.assertTrue(self.dest.has_clip)
