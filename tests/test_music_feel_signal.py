"""Measure synthetic calibration tones, amplitude steps and silence from local WAVs."""
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from music_feel_signal import signal


class MusicFeelSignal(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="signal check ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, pcm, rate=16000, channels=1):
        path = self.root / name
        with wave.open(str(path), "wb") as stream:
            stream.setparams((channels, 2, rate, 0, "NONE", ""))
            stream.writeframes(pcm)
        return path

    def test_equal_amplitude_tones_have_similar_rms_and_distinct_brightness(self):
        def brightness(hz):
            pcm = b"".join(struct.pack("<h", round(16384 * math.sin(math.tau * hz * i / 48000)))
                           for i in range(48000))
            result = signal(self.write(f"тон {hz}.wav", pcm, 48000), 1.0)
            levels = result["envelope"]
            self.assertEqual(len(levels), 50)
            self.assertTrue(all(0 <= level <= 1 for level in levels))
            self.assertAlmostEqual(sum(levels) / len(levels), .5 / math.sqrt(2), delta=.015)
            self.assertEqual(result["clippedFraction"], 0)
            self.assertTrue(0 <= result["brightness"] <= 1)
            return result["brightness"]

        self.assertGreater(brightness(4500) - brightness(160), .3)

    def test_steps_and_both_clipping_polarities(self):
        pcm = b"".join(struct.pack("<h", value) * 3200
                       for value in (0, 8192, 16384, 32767, -32768))
        result = signal(self.write("steps.wav", pcm), 1.0)
        self.assertAlmostEqual(result["analyzedSeconds"], 1)
        self.assertAlmostEqual(result["clippedFraction"], .4, delta=.002)
        self.assertEqual(len(result["envelope"]), 50)
        for i, target in enumerate((0, .25, .5, 1, 1)):
            self.assertAlmostEqual(result["envelope"][10 * i + 5], target, delta=.001)

    def test_analysis_caps_at_first_ninety_seconds(self):
        pcm = bytes(90 * 16000 * 2) + struct.pack("<h", 32767) * 16000
        result = signal(self.write("long.wav", pcm), 91.0)
        self.assertEqual(result["analyzedSeconds"], 90)
        self.assertEqual(len(result["envelope"]), 4500)
        self.assertEqual(max(result["envelope"]), 0)
        self.assertEqual(result["brightness"], 0)
        self.assertEqual(result["clippedFraction"], 0)

    def test_statistics_follow_the_mono_downmix(self):
        pcm = struct.pack("<hh", 32767, -32767) * 16000
        result = signal(self.write("opposite.wav", pcm, channels=2), 1.0)
        self.assertEqual(result["envelope"], [0] * 50)
        self.assertEqual(result["clippedFraction"], 0)

    def test_partial_last_window_uses_actual_sample_count(self):
        path = self.write("fraction.wav", bytes(320 * 2) + struct.pack("<h", 16384) * 160)
        for requested, expected in ((.025, .025), (2.0, .03)):
            result = signal(path, requested)
            self.assertAlmostEqual(result["analyzedSeconds"], expected)
            self.assertEqual(len(result["envelope"]), 2)
            self.assertEqual(result["envelope"][0], 0)
            self.assertAlmostEqual(result["envelope"][1], .5, delta=.001)

    def test_invalid_durations_and_sources(self):
        path = self.write("valid.wav", bytes(16000 * 2))
        for duration in (True, 0, -1, .00001, float("inf"), float("nan")):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                signal(path, duration)
        link = self.root / "alias.wav"
        link.symlink_to(path)
        invalid = self.root / "invalid.wav"
        invalid.write_bytes(b"invalid audio")
        for source in (link, invalid, self.root / "missing.wav"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                signal(source, 1.0)


if __name__ == "__main__":
    unittest.main()
