import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from music import local_music, spoken_command
from personalization import Profile
from providers import Ollama
from refinement import Session
from studio import main, plan


class PersonalTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.profile = Profile(self.root)
        self.addCleanup(self.profile.close)

    def command(self, text, session=None):
        head, _, args = text.partition(" ")
        return self.profile.handle(head, args, lambda name: name+".adg", session)

    def test_default_privacy(self):
        p = self.profile
        self.assertFalse(p.logging)
        p.execute("private", {}, [], lambda: ["Played"])
        self.assertFalse(p.path.exists())
        self.command("/prefer bass Abel Bass")
        self.assertFalse(p.logging)
        self.assertEqual(self.command("/feedback list"), "No events.")

    def test_style_override_and_explicit_request(self):
        self.command("/prefer bass Upright Bass")
        self.command("/prefer liquid bass Sub Mellow")
        self.command("/prefer liquid drums Street Mind Kit")
        self.command("/prefer liquid swing 58")
        self.command("/prefer liquid bpm 170")
        self.command("/prefer variation 18")
        p = self.profile
        request = local_music("/groove F minor 4 liquid 174")
        action = p.music(request)
        self.assertEqual(action["instruments"][:2], ["Street Mind Kit.adg","Sub Mellow.adg"])
        self.assertEqual((action["bpm"], action["swing"]), (174, .58))
        self.assertEqual(p.music(local_music("/vary 4"))["amount"], .18)
        named = dict(request, swing=.51, instruments=["Kit", "Bass", "Keys"])
        self.assertEqual(p.music(named)["instruments"], named["instruments"])
        self.assertEqual(p.music(named)["swing"], .51)
        self.assertEqual(p.music(dict(request,style="dub"))["instruments"][1], "Upright Bass.adg")
        self.assertNotIn("swing", p.music(dict(request, style="dub")))
        self.command("/forget liquid bass")
        self.assertEqual(p.music(request)["instruments"][1], "Upright Bass.adg")
        self.command("/prefs off")
        self.assertEqual(p.music(request), request)
        self.assertFalse(p.retrieve("liquid drums"))
        self.command("/prefs on")
        with self.assertRaises(ValueError):
            self.command("/prefer swing 105")

    def test_alias_reopens_and_cannot_invoke_management_commands(self):
        self.command("/alias My pocket = /groove F minor 4 liquid 174")
        with self.assertRaises(ValueError):
            self.command("/alias hook = /feedback clear")
        self.profile.close()
        other = Profile(self.root)
        self.addCleanup(other.close)
        self.assertEqual(other.expand("My pocket."), "/groove F minor 4 liquid 174")
        self.assertEqual(other.expand("My pocket bass"), "My pocket bass")
        self.assertEqual(other.expand("/stop"), "/stop")

    def test_only_local_relevant_hints(self):
        self.command("/remember piano = Soft chords")
        self.command("/remember trumpet = Loud brass")
        local = Ollama()
        cloud = Mock()
        for provider in (local, cloud):
            provider.generate = Mock(return_value={"actions":[dict(op="play")]})
            plan(provider, "Make the piano float", {}, [], profile=self.profile)
            text = provider.generate.call_args.args[0][1]["content"]
            self.assertEqual("Soft chords" in text, provider is local)
            self.assertNotIn("Loud brass", text)
        self.command("/forget note piano")
        self.assertFalse(self.profile.retrieve("piano"))

    def test_reuse_loaded_device_without_manual_hits(self):
        setting = dict(op="set", device="Reverb", param="Dry/Wet", percent=19)
        model = Mock()
        model.generate.return_value = {"actions":[dict(op="effect", name="Reverb"), setting]}
        state = dict(devices=[dict(name="Reverb", params=["Dry/Wet"])])
        self.assertEqual(plan(model,"Make my piano sound spacious",state,[],[]), [setting])

    def test_feedback_review_delete_and_errors(self):
        p = self.profile
        self.command("/feedback on")
        actions = [dict(op="instrument",name="Sub Mellow")]
        p.execute("liquid bass", dict(target=[0,"Bass"],audio="private"), actions, lambda: ["loaded"])
        self.command("/accept sounds right")
        self.assertIn("Sub Mellow", str(p.retrieve("Add a liquid bass")))
        self.assertNotIn("private", self.command("/feedback show 1"))
        self.command("/reject too loud")
        self.assertEqual(p.retrieve("liquid bass"), [])
        with self.assertRaisesRegex(ValueError, "not found"):
            p.execute("bad", {}, [], Mock(side_effect=ValueError("not found")), parent=1)
        self.assertIn("1 corrections", self.command("/feedback stats"))
        self.assertIn("not found", self.command("/feedback show 2"))
        self.command("/feedback off")
        self.command("/feedback delete 1")
        self.assertIn("parent = None", self.command("/feedback show 2"))
        self.command("/feedback clear")
        self.assertEqual(self.command("/feedback list"), "No events.")

    def test_console_corrections_and_voice(self):
        commands = ["/feedback on","/prefer bass Abel Bass","/listen",
                    "/reject too bright","/correct /groove F minor 4 dub","/accept","/quit"]
        with patch("studio.ROOT", self.root), patch("builtins.input", side_effect=commands), \
                patch("studio.speech", side_effect=["Build a full liquid groove.", "Stop listening."]), \
                patch("studio.catalog", return_value=["Abel Bass.adg"]), \
                patch("studio.live", return_value=dict(bar=4,bpm=120,target=[0,"Bass"])), \
                patch("studio.run_actions",return_value=["launched"]) as run:
            main(Mock(), Mock())
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[0].args[0][4]["name"], "Abel Bass.adg")
        p = Profile(self.root)
        self.addCleanup(p.close)
        self.assertIn("1 accepted", p.feedback("stats"))
        self.assertIn("parent = 1", p.feedback("show 2"))
        self.assertIn("launched", p.feedback("show 1"))
        self.assertIn("Abel Bass", str(p.retrieve("full liquid groove")))

    def test_pairwise_preference_is_bounded_and_reversible(self):
        self.assertEqual(spoken_command("Slash prefer pass two over zero."), "/prefer pass 2 over 0")
        session = Session(None,"test",Mock())
        session.passes = [({},dict(components=dict(groove=6,dynamics=2))),
                          ({},dict(components=dict(groove=2,dynamics=6)))]
        for _ in range(15):
            self.command("/prefer pass 1 over 0",session)
        self.assertEqual(self.profile.get("scoring"), dict(groove=2, dynamics=.5))
        self.assertIn("personal", session.scores(self.profile.get("scoring")))
        session.live.assert_not_called()
        self.command("/forget scoring")
        self.assertIsNone(self.profile.get("scoring"))

    @patch("refinement.time.sleep")
    @patch("refinement.record", return_value=(None, 44100, "output"))
    @patch("refinement.assess")
    def test_personal_weights_change_a_close_decision(self, assess, record, sleep):
        session = Session(Mock(beats=8, bpm=120, mix={"character": {}}), "test",
                          Mock(return_value={"Drums": ["hats"]}))
        def measurement(groove, dynamics):
            return dict(score=groove+dynamics, error=10, bands=[0,2,0,-2], crest=2, width=.1,
                        peak=-5, correlation=.8, components=dict(groove=groove, dynamics=dynamics))
        assess.side_effect = [measurement(5,3), measurement(3,5.1)]
        session.run(None, 1, weights={"groove": 1.2, "dynamics": .8})
        self.assertEqual(session.best, 1)
        self.assertEqual(session.passes[1][1]["default_score"], 8.1)
