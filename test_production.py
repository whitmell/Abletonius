import unittest
from unittest.mock import patch

import numpy as np

from production import ambience, chain
from reference import Sketch


class ProductionTests(unittest.TestCase):
    def test_delay_requires_decaying_copies(self):
        rng = np.random.default_rng(123)
        x = np.zeros(44100*4)
        for i in (4410, 92610):
            a = rng.normal(size=2205)
            for k in range(3):
                j = i+k*22050
                x[j:j+len(a)] = a*.3**k
        self.assertEqual(ambience(np.stack([x, x]), [], 120), dict(steps=4, feedback=30))
        self.assertEqual(ambience(np.zeros((2, 44100)), [], 120), {})
        beat = np.tile(np.r_[np.zeros(19845), a], 8)
        self.assertEqual(ambience(np.stack([beat, beat]), [], 120), {})

    def test_two_exponential_releases(self):
        t = np.arange(44100)/44100
        x = np.tile(10**(-3*np.maximum(t-.2, 0)/1.2)*np.sin(2*np.pi*400*t), 2)
        space = ambience(np.stack([x, x]), [[60, 0, .4, 80], [62, 2, .4, 80]], 120)
        self.assertAlmostEqual(space["decay"], 1.2, places=2)

    def test_no_difference_and_old_probe(self):
        target = dict(bands=[10, 20, 60, 10], width=.5, crest=14)
        self.assertEqual(chain("Bass", target, target), [])
        old = chain("Harmony", target, {"width": .5}, ("Reverb", 8))
        self.assertEqual(old[0][1], {"Dry/Wet": 8})

    def test_controls_and_modes(self):
        target = dict(bands=[10, 10, 65, 15], width=.9, crest=9, space=dict(
            steps=3, feedback=25, decay=1.2))
        preset = dict(bands=[20, 40, 35, 5], width=.5, crest=16)
        parts = [(("Harmony", ["Keys"], ("Reverb", 8)), [[60, 0, 1, 90]])]
        sketch = Sketch(120, 4, parts, features={"Harmony": target})
        devices = ["Channel EQ", "Compressor", "Saturator", "Delay", "Reverb", "Utility"]
        with patch.object(sketch, "matched", return_value=(parts, {}, {"Harmony": preset})):
            actions = sketch.actions(["Keys"], devices)
            self.assertEqual([a["name"] for a in actions if a["op"] == "effect"], devices)
            self.assertTrue(all(0 <= a["percent"] <= 100 for a in actions if a["op"] == "set"))
            for mode in ("classic", "dry"):
                alt = sketch.actions(["Keys"], devices, mode)
                self.assertEqual(alt[-1], actions[-1])
                self.assertEqual([a["percent"] for a in alt if a["op"] == "set"],
                                 [8] if mode == "classic" else [])
            self.assertFalse(any(a["op"] == "set" for a in sketch.actions(["Keys"], [])))
