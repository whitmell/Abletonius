import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from Abletonius import execute
from build_knowledge import sections, chunks
from knowledge import ask, knowledge_request, runtime_docs
from studio import check_targets, handle_question, plan, run_actions


DOC = dict(title="Guitar", edition="Intro", version="Live 12", group="production",
           source="local manual", text="Try a modest wet signal.")


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(target=[0, "Guitar"], tracks=[dict(name="Guitar", midi=False)],
                          devices=[dict(name="Reverb", params=["Dry/Wet", "Decay Time"])],
                          available_effects=["Delay", "Reverb"], bpm=120, bar=4)

    def test_sections_and_shortcuts(self):
        article = BeautifulSoup('<article><h1>Keys</h1><h2 id="tracks">Tracks</h2>'
                                '<table><tr><th></th><th>Windows</th><th>Mac</th></tr>'
                                '<tr><td>Insert</td><td>Ctrl T</td><td>Cmd T</td></tr>'
                                '</table></article>', 'html.parser').article
        title, fragment, lines = next(sections(article))
        self.assertEqual((title, fragment), ("Keys / Tracks", "tracks"))
        self.assertIn("Insert Windows Ctrl T Mac Cmd T.", lines)
        self.assertEqual(list(chunks(["a b c d"], 3)), ["a b", "c d"])

    def test_citation_is_from_retrieval(self):
        model = Mock()
        model.answer.return_value = dict(answer="Try Reverb", sources=[1])
        self.assertIn("local manual", ask(model, "What should I try?", [DOC]))
        model.answer.return_value = dict(answer="invented", sources=[99])
        self.assertNotIn("invented", ask(model, "Why?", [DOC]))
        model.generate.assert_not_called()

    def test_read_only(self):
        with patch("knowledge.lookup", return_value="answer"), patch("studio.live") as live, patch("studio.print"):
            self.assertTrue(handle_question("How do I delete a track?", Mock()))
            self.assertTrue(handle_question("/ask Add Reverb", Mock()))
            live.assert_not_called()
        self.assertIsNone(knowledge_request("Set tempo to 100"))

    def test_effect_inventory(self):
        browser = Obj(audio_effects=Obj(children=[
            Obj(is_loadable=False, is_folder=True, children=[Obj(is_loadable=True, name="Delay")]),
            Obj(is_loadable=True, name="Reverb")]))
        song = Obj(view=Obj(selected_track=None))
        self.assertEqual(execute(song, browser, {"op":"effects"}, Obj), ["Delay", "Reverb"])

    def test_live_sources(self):
        docs = runtime_docs(self.state, ["Reverb"], ["Grand Piano"])
        self.assertIn("Guitar", docs[0]["text"])
        self.assertEqual(docs[1]["text"], "Reverb")
        self.assertIn("Grand Piano", docs[2]["text"])
        self.assertIn("Decay Time", docs[3]["text"])

    def test_reuse_loaded_effect(self):
        model = Mock()
        knob = dict(op="set", device="Reverb", param="Dry/Wet", percent=20)
        model.generate.return_value = dict(actions=[dict(op="effect", name="Reverb"), knob])
        self.assertEqual(plan(model, "Float in space", self.state, [], [DOC]), [knob])
        self.assertIn(DOC["text"], model.generate.call_args.args[0][1]["content"])

    @patch("studio.live")
    def test_no_partial_changes_for_unavailable_effect_or_parameter(self, live):
        for invalid in [dict(op="effect", name="Echo"),
                        dict(op="set", device="Reverb", param="Imaginary", percent=10)]:
            with self.assertRaises(ValueError):
                run_actions([dict(op="tempo", bpm=80), invalid], self.state, "test", [])
        live.assert_not_called()

    def test_track_budget(self):
        self.state["tracks"] *= 15
        action = dict(op="create", kind="midi", name="One")
        check_targets([action], self.state, "test")
        with self.assertRaisesRegex(ValueError, "16"):
            check_targets([action, action], self.state, "test")

    @patch("studio.print")
    @patch("studio.time.sleep")
    @patch("studio.live")
    def test_load_before_checking_new_parameter(self, live, sleep, output):
        state = dict(self.state, devices=[])
        live.side_effect = ["Requested Reverb", self.state, "20%"]
        run_actions([dict(op="effect", name="Reverb"),
                     dict(op="set", device="reverb", param="dry/wet", percent=20)], state, "test", [])
        self.assertEqual(live.call_args.args[0]["param"], "Dry/Wet")
