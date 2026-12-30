"""Tempo estimates from synthetic RMS envelopes, without audio files."""
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from music_feel_rhythm import rhythm


def pulses(bpm, rate=50):
    levels = [.02] * (8 * rate)
    for n in range(8 * bpm // 60):
        # Round each onset independently so fractional frame periods do not drift.
        frame = round(rate * (.1 + 60 * n / bpm))
        levels[frame:frame + 3] = [.8, .5, .2]
    return levels


class RhythmTests(unittest.TestCase):
    def test_regular_pulses(self):
        for bpm in (60, 90, 120, 185):
            with self.subTest(bpm=bpm):
                result = rhythm(pulses(bpm))
                self.assertAlmostEqual(result["tempoBpm"], bpm, delta=2)
                self.assertTrue(.75 <= result["tempoConfidence"] <= 1, result)
                self.assertTrue(0 < result["pulse"] <= 1, result)

    def test_nondefault_rate(self):
        result = rhythm(pulses(90, rate=75), rate=75)
        self.assertAlmostEqual(result["tempoBpm"], 90, delta=2)

    def test_missing_pulse_and_weaker_transients(self):
        levels = pulses(120)
        levels[105:108] = [.02] * 3
        for frame in (41, 193, 244, 333):
            levels[frame] = .12
        result = rhythm(levels)
        self.assertAlmostEqual(result["tempoBpm"], 120, delta=2)
        self.assertTrue(0 < result["tempoConfidence"] <= 1, result)

    def test_no_tempo_from_silence_constant_level_or_single_onset(self):
        for signal in ([0.] * 400, [.4] * 400, [0.] * 200 + [.4] * 200):
            with self.subTest(start=signal[0], end=signal[-1]):
                result = rhythm(signal)
                self.assertIsNone(result["tempoBpm"])
                self.assertTrue(0 <= result["tempoConfidence"] < .1, result)
                self.assertEqual(result["pulse"], 0)

    def test_rejects_invalid_levels_and_rates(self):
        for level in (-.1, 1.1, float("nan"), True):
            with self.subTest(level=level), self.assertRaises(ValueError):
                rhythm([0, level, 0])
        for rate in (0, float("inf")):
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                rhythm(pulses(120), rate=rate)


if __name__ == "__main__":
    unittest.main()
