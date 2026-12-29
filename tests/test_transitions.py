"""Offline video and audio checks for motion transitions."""
import array
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from project import validate
from reel import probe
from transitions import STYLES, frame, field, join


class TransitionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def clip(self, color, fps, sound=False):
        target = self.root/(color+" example.mp4")
        cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s=96x64:d=1:r={fps}"]
        if sound:
            cmd += ["-f", "lavfi", "-i", "sine=frequency=450:duration=1", "-c:a", "aac"]
        subprocess.run(cmd+["-c:v", "libx264", str(target)], check=True)
        return target

    def test_motion_and_endpoints(self):
        a = Image.new("RGB", (96, 64), "red")
        ImageDraw.Draw(a).rectangle((27, 21, 68, 42), fill="white")
        b = Image.new("RGB", a.size, "blue")
        outputs = set()
        for style in STYLES:
            wave = field(style, a.size)
            self.assertEqual(frame(a, b, 0, style, wave, .1), a)
            self.assertEqual(frame(a, b, 1, style, wave, .1), b)
            mid = frame(a, b, .5, style, wave, .1)
            outputs.add(mid.tobytes())
            self.assertNotEqual(mid, frame(a, b, .3, style, wave, .1))
            if style == "swipe":
                self.assertEqual(mid.getpixel((1, 0)), (255, 0, 0))
                self.assertEqual(mid.getpixel((94, 0)), (0, 0, 255))
            if style == "zoom-in":
                self.assertGreater(mid.getpixel((25, 30))[1], 120)
        self.assertEqual(len(outputs), len(STYLES))

    def test_join_audio_fade_and_count(self):
        a, b = self.clip("red", 25, True), self.clip("blue", 30)
        dest = join(a, b, self.root/"joined.mp4", "swipe", .5)
        info = probe(dest)
        self.assertAlmostEqual(info["duration"], 1.5, places=3)
        self.assertAlmostEqual(info["audio_duration"], 1.5, delta=.024)
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(dest), "-vn",
                                       "-ac", "1", "-ar", "48000", "-f", "s16le", "-"])
        sound = array.array("h", raw)
        peak = max(sound[8000:12000])
        self.assertGreater(peak, 2000)
        self.assertAlmostEqual(max(sound[35400:36600])/peak, .5, delta=.1)
        self.assertLess(max(sound[54000:60000]), 40)
        with self.assertRaises(FileExistsError):
            join(a, b, dest, "film-burn")
        with self.assertRaises(ValueError):
            join(a, b, self.root/"too-long.mp4", "zoom-in", 1)

    def test_edited_project_and_silent_join(self):
        a, b = self.clip("red", 30), self.clip("blue", 24)
        dest = join(a, b, self.root/"silent.mp4", "zoom-out", .4)
        self.assertIsNone(probe(dest)["audio"])
        path = join(a, b, self.root/"new"/"timeline", "film-burn", .4, "80x96", "contain", True)
        data = json.loads(path.read_text())
        clips = validate(data, path.parent)["clips"]
        self.assertFalse(Path(data["clips"][0]["path"]).is_absolute())
        self.assertEqual(clips[0]["fadeOut"], .4)
        self.assertEqual(clips[1]["fadeIn"], .4)
        self.assertEqual(clips[2]["at"], .6)
        self.assertEqual(clips[2]["volume"], 0)
        self.assertEqual(probe(clips[2]["path"])["duration"], .4)


if __name__ == "__main__":
    unittest.main()
