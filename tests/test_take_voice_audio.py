"""Test source-time decoding with synthetic pulses and silence only."""
from array import array
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from take_voice_audio import decode


class TakeVoiceAudio(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.media = Path(folder.name) / "-take with spaces.wav"
        self.signal = array("h", [0] * 8000 + [1234, -5678] * 4000 + [0] * 8000)
        self.write_pcm(self.signal, 8000, 1)

    def write_pcm(self, samples, rate, channels):
        samples = samples[:]
        if sys.byteorder == "big":
            samples.byteswap()
        with wave.open(str(self.media), "wb") as output:
            output.setparams((channels, 2, rate, 0, "NONE", ""))
            output.writeframes(samples.tobytes())

    def test_exact_source_samples(self):
        for start, end in [(0.9, 1.2), (1.000125, 1.55), (31/30, 62/30), (1, 3)]:
            with self.subTest(start=start, end=end):
                samples = decode(str(self.media), start, end)
                self.assertEqual(samples.typecode, "h")
                self.assertEqual(samples, self.signal[round(start*8000):round(end*8000)])

    def test_downmix_and_resample(self):
        self.write_pcm(array("h", [6000, -2000] * 48000), 48000, 2)
        samples = decode(self.media, .125, .625)
        self.assertEqual(len(samples), 4000)
        self.assertAlmostEqual(samples[1000], 2000, delta=2)

    def test_nearest_frame_can_end_just_after_the_audio(self):
        samples = decode(self.media, 1.5, 3.01)
        self.assertEqual(samples, self.signal[12000:])
        with self.assertRaises(ValueError):
            decode(self.media, 1.5, 3.03)

    def test_missing_silent_or_partial_audio(self):
        for start, end in [(0, 0.9), (1.5, 3.1), (4, 5)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                decode(self.media, start, end)
        self.media.write_text("ffconcat version 1.0\nfile 'other.wav'\n", encoding="ascii")
        with self.assertRaises(ValueError):
            decode(self.media, 0, 1)

    def test_no_audio_stream(self):
        video = self.media.with_suffix(".mov")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=black:s=64x64:d=1", "-c:v", "mpeg4", "-an", str(video)],
                       check=True, timeout=10)
        with self.assertRaises(ValueError):
            decode(video, 0, 1)

    def test_bad_paths_and_times_do_not_spawn(self):
        with patch("take_voice_audio.subprocess.run") as run:
            for path in (None, self.media.parent, "https://invalid.example/clip", "pipe:0"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    decode(path, 0, 1)
            for start, end in [(-1, 1), (1, 1), (2, 1), (1, 31.1), (0, float("nan")),
                               (0, float("inf")), (10**400, 10**400 + 1), (True, 2), ("1", 2), (0, .000001)]:
                with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                    decode(self.media, start, end)
            run.assert_not_called()

    def test_timeout_does_not_escape_as_subprocess_error(self):
        with patch("take_voice_audio.subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 30)):
            with self.assertRaises(ValueError):
                decode(self.media, 0, 1)
