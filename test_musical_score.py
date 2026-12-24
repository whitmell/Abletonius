import json
import unittest
from types import SimpleNamespace

import numpy as np

from acoustic import describe
from alignment import accents, profile
from musical_score import character, score_parts
from refinement import assess


def phrase(rate=16000, offset=0, sustain=15, harmonic=0, reverse=False):
    """Four beats of alternating accented notes and offbeat noise."""
    t = np.arange(rate//4)/rate
    rng = np.random.default_rng(13)
    hat = rng.normal(size=len(t))*.16*np.exp(-80*t)
    notes = [220, 330, 440, 554, 330, 277, 220, 440]
    if reverse:
        notes.reverse()
    result = []
    for i, freq in enumerate(notes):
        wave = np.sin(2*np.pi*freq*t)+harmonic*np.sin(2*np.pi*freq*3*t)
        result.append(wave*np.exp(-sustain*t)*(.5 if i%2 else 1)+np.roll(hat, round(.11*rate)))
    x = np.roll(np.concatenate(result), round(offset*rate))
    return np.stack([x, x], axis=1).astype(np.float32)*.3


class MusicalScoreTests(unittest.TestCase):
    def setUp(self):
        self.audio = phrase()
        self.features = character(self.audio, 16000, 4)

    def compare(self, **kwargs):
        other = character(phrase(**kwargs), kwargs.get("rate", 16000), 4)
        return score_parts(self.features, other, 0, 0, 0, 0)

    def test_gain_invariance_and_serialization(self):
        copy = json.loads(json.dumps(self.features, allow_nan=False))
        quieter = character(self.audio*.1, 16000, 4)
        self.assertLess(sum(score_parts(copy, quieter, 0, 0, 0, 0).values()), .001)
        self.assertLess(sum(self.compare(rate=44100).values()), 1)

    def test_musical_changes_with_identical_broad_band_score(self):
        self.assertGreater(self.compare(reverse=True)["harmony"], 2)
        self.assertGreater(self.compare(offset=.065)["groove"], 3)
        self.assertGreater(self.compare(harmonic=.8)["tone"], 1)
        self.assertGreater(self.compare(sustain=3)["dynamics"], 2)

    def test_full_scoring_with_capture_latency_and_old_session(self):
        x = self.audio
        mix = describe(x, 16000)
        sketch = SimpleNamespace(bpm=120, beats=4, pattern=accents(x, 16000),
                                 low_peak=profile(x, 16000)[0], mix=mix)
        delayed = np.pad(.5*x, ((4800, 4000), (0, 0)))
        self.assertNotIn("components", assess(sketch, delayed, 16000))
        mix["character"] = self.features
        result = assess(sketch, delayed, 16000)
        self.assertAlmostEqual(result["lag"], .3, places=2)
        self.assertAlmostEqual(result["score"], sum(result["components"].values()))
        self.assertLess(result["score"], .01)

    def test_quiet_portions_and_stereo_polarity(self):
        x = self.audio.copy()
        x[:16000] = 0
        reference = character(x, 16000, 4)
        x[:, 1] *= -1
        observed = character(x, 16000, 4)
        self.assertLess(sum(score_parts(reference, observed, 0, 0, 0, 0).values()), 1e-6)
