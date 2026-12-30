"""Synthetic speech frames for the offline fundamental-frequency estimator."""
from array import array
import math
from pathlib import Path
import random
import sys
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from take_voice_pitch import pitch


RATE = 8000
FRAME = 400
HOP = 200


def voiced(hz, harmonics=(1, .43, .21), gain=10000, bias=0, length=FRAME):
    """A short vowel-like burst with a soft onset and release."""
    samples = array("h")
    for i in range(length):
        phase = math.tau * hz * i / RATE
        envelope = min(1, i / 32, (length - 1 - i) / 32)
        value = sum(level * math.sin(n * phase) for n, level in enumerate(harmonics, 1))
        samples.append(round(bias + gain * envelope * value))
    return samples


class TakeVoicePitch(unittest.TestCase):
    def assert_voiced(self, samples, expected):
        hz, periodicity = pitch(samples, RATE)
        self.assertIsNotNone(hz)
        self.assertAlmostEqual(hz, expected, delta=expected * .035)
        self.assertGreaterEqual(periodicity, .5)
        self.assertLessEqual(periodicity, 1)

    def test_silence_and_constant_offsets_have_no_pitch(self):
        for value in (0, 6500, -12000):
            with self.subTest(value=value):
                self.assertEqual(pitch(array("h", [value]) * FRAME, RATE), (None, 0))

    def test_aperiodic_noise_is_unvoiced(self):
        rng = random.Random(725)
        for amplitude in (300, 7500, 30000):
            with self.subTest(amplitude=amplitude):
                noise = array("h", (rng.randint(-amplitude, amplitude) for _ in range(FRAME)))
                hz, periodicity = pitch(noise, RATE)
                self.assertIsNone(hz)
                self.assertGreaterEqual(periodicity, 0)
                self.assertLess(periodicity, .5)

    def test_out_of_range_bursts_do_not_create_false_octaves(self):
        for hz in (50, 60, 450, 600):
            with self.subTest(hz=hz):
                result, periodicity = pitch(voiced(hz), RATE)
                self.assertIsNone(result)
                self.assertTrue(0 <= periodicity <= 1)

    def test_truncated_tail_has_too_few_samples(self):
        burst = voiced(165)
        for length in (0, 1, 80):
            with self.subTest(length=length):
                self.assertEqual(pitch(burst[:length], RATE), (None, 0))

    def test_voiced_burst_with_background_noise(self):
        rng = random.Random(781)
        samples = array("h", (x + rng.randint(-2400, 2400) for x in voiced(142)))
        self.assert_voiced(samples, 142)

    def test_low_and_high_voices_across_overlapping_frames(self):
        for hz in (78, 117, 182, 253, 327, 386):
            burst = voiced(hz, length=FRAME + 2 * HOP)
            for start in (0, HOP, 2 * HOP):
                with self.subTest(hz=hz, start=start):
                    self.assert_voiced(burst[start:start + FRAME], hz)

    def test_stronger_second_harmonic_is_not_the_fundamental(self):
        for hz in (94, 153):
            with self.subTest(hz=hz):
                self.assert_voiced(voiced(hz, harmonics=(.28, 1, .55, .2)), hz)

    def test_level_polarity_and_bias_keep_the_same_pitch(self):
        for gain, bias in ((1200, 0), (-9000, 0), (12000, 5000), (5000, -6000)):
            with self.subTest(gain=gain, bias=bias):
                self.assert_voiced(voiced(169, gain=gain, bias=bias), 169)
