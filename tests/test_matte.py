"""Offline smoke tests for the macOS Vision worker."""
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/matte.py"
PHOTO = Path("/Library/User Pictures/Animals/Penguin.heic")
SUPPORTED = (sys.platform == "darwin" and int(platform.mac_ver()[0].split(".")[0]) >= 14
             and all(shutil.which(x) for x in ("ffmpeg", "ffprobe", "xcrun", "sips")))


@unittest.skipUnless(SUPPORTED, "requires macOS 14+, FFmpeg and Swift")
class VisionMatte(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def cli(self, *args, succeeds=True):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], cwd=self.root,
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return result

    def ffmpeg(self, *args):
        return subprocess.check_output(["ffmpeg", "-v", "error", "-n", *args], cwd=self.root)

    def test_empty_and_no_overwrite(self):
        self.ffmpeg("-f", "lavfi", "-i", "color=black:s=256x256:d=0.25", "empty.mp4")
        outcome = self.cli("empty.mp4", "--out", "missing.mov", succeeds=False)
        self.assertIn("No person foreground", outcome.stderr)
        self.assertFalse((self.root/"missing.mov").exists())
        (self.root/"keep.mov").write_bytes(b"untouched")
        self.cli("empty.mp4", "--out", "keep.mov", succeeds=False)
        self.assertEqual((self.root/"keep.mov").read_bytes(), b"untouched")

    @unittest.skipUnless(PHOTO.is_file(), "needs the standard macOS Penguin account picture")
    def test_object_alpha_and_sound(self):
        subprocess.run(["sips", "-s", "format", "png", str(PHOTO), "--out", "image.png"],
                       cwd=self.root, check=True, stdout=subprocess.DEVNULL)
        self.ffmpeg("-loop", "1", "-i", "image.png", "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=mono", "-t", "0.4", "-vf", "scale=256:256",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "clip.mp4")
        self.cli("clip.mp4", "--mode", "object", "-o", "layer.mov")
        streams = json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", "layer.mov"],
            cwd=self.root))["streams"]
        self.assertEqual([s["codec_name"] for s in streams], ["prores", "aac"])
        for stream in streams:
            self.assertAlmostEqual(float(stream["duration"]), .4, delta=.04)
        self.assertTrue(streams[0]["pix_fmt"].startswith("yuva"))
        alpha = self.ffmpeg("-i", "layer.mov", "-vf", "alphaextract", "-frames:v", "1",
                            "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1")
        self.assertLess(alpha[0], 24)
        self.assertGreater(alpha[210*256+128], 230)
