import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock

import numpy as np
from Abletonius import execute, write_clip
from melody import transcribe
from studio import live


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
