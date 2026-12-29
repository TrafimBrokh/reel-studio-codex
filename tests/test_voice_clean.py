"""Offline dialogue-cleanup tests. The neural test uses an existing model cache."""
from array import array
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts/voice_clean.py"


class VoiceClean(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="dialogue test ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def cli(self, *args, succeeds=True):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), *args],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return json.loads(result.stdout) if succeeds else result.stderr

    def ffmpeg(self, *args):
        return subprocess.check_output(["ffmpeg", "-v", "error", "-n", *args], cwd=self.root)

    def samples(self, path):
        return array("f", self.ffmpeg("-i", path, "-map", "0:a", "-ac", "1",
                                      "-ar", "48000", "-f", "f32le", "-"))

    def test_spectral_peak_and_duration(self):
        self.ffmpeg("-f", "lavfi", "-i", r"aevalsrc=eq(n\,24000):s=48000:d=1", "raw input.wav")
        result = self.cli("raw input.wav", "-o", "clean.wav", "--engine", "spectral")
        self.assertEqual(result["engine"], "spectral")
        samples = self.samples("clean.wav")
        self.assertEqual(len(samples), 48000)
        self.assertAlmostEqual(samples.index(max(samples)), 24000, delta=2)
        self.assertTrue(.5 < max(samples) < .85)
        self.cli("raw input.wav", "-o", "clean.wav", succeeds=False)
        self.assertEqual(self.samples("clean.wav"), samples)

    def test_keeps_video_and_delayed_audio(self):
        self.ffmpeg("-f", "lavfi", "-i", "testsrc2=s=64x64:r=30:d=1", "-itsoffset", "0.2",
                    "-f", "lavfi", "-i", r"aevalsrc=eq(n\,24000):s=48000:d=1",
                    "-c:v", "libx264", "-c:a", "aac", "clip.mp4")
        self.cli("clip.mp4", "--engine", "spectral", "-o", "out.mp4")
        frames = [self.ffmpeg("-i", p, "-map", "0:v", "-f", "rawvideo", "-")
                  for p in ("clip.mp4", "out.mp4")]
        self.assertEqual(*frames)
        audio = self.samples("out.mp4")
        self.assertAlmostEqual(len(audio), 48000, delta=1024)
        self.assertAlmostEqual(audio.index(max(audio)), .7*48000, delta=100)

    def test_requires_audio(self):
        self.ffmpeg("-f", "lavfi", "-i", "color=s=64x64:d=0.1", "blank.mp4")
        self.assertIn("No audio", self.cli("blank.mp4", "-o", "out.wav", succeeds=False))
        self.assertFalse((self.root/"out.wav").exists())

    def test_neural_keeps_time_and_limits_peaks(self):
        if not (Path.home()/".local/share/reel-studio/models/voice/std.rnnn").is_file():
            self.skipTest("Run voice_clean.py --setup to test the neural path")
        if b" arnndn " not in self.ffmpeg("-filters"):
            self.skipTest("FFmpeg lacks arnndn")
        self.ffmpeg("-f", "lavfi", "-i", r"aevalsrc=eq(n\,24000):s=48000:d=1", "input.wav")
        self.assertEqual(self.cli("input.wav", "-o", "out.wav")["engine"], "neural")
        audio = self.samples("out.wav")
        self.assertEqual(len(audio), 48000)
        self.assertAlmostEqual(audio.index(max(audio)), 24000, delta=2)
        self.assertTrue(.01 < max(audio) < .85)


if __name__ == "__main__":
    unittest.main()
