"""Offline transcript alignment and camera switching tests."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import write_srt
from multicam import synchronize
from project import validate


class CameraTests(unittest.TestCase):
    def test_outliers_and_ambiguity(self):
        master = [(0, 30, "Привет, мир!"), (30, 60, "Давайте начнём"),
                  (60, 90, "Первый кадр"), (90, 120, "Много много разных важных слов")]
        other = [(a+d, b+d, text.upper()) for (a, b, text), d in zip(master, [12, 13, 12, 75])]
        self.assertEqual(synchronize(master, other), (12, 3, 4))
        self.assertEqual(synchronize(other, master), (-12, 3, 4))
        with self.assertRaises(ValueError):
            synchronize(master, other[:1])
        with self.assertRaises(ValueError):
            synchronize(master, other[2:])
        with self.assertRaises(ValueError):
            synchronize(master, [(0, 30, "Something unrelated")])

    def test_generated_timeline(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            video = d/"primary camera.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=96x128:d=4",
                            "-f", "lavfi", "-i", "anullsrc=d=4", "-c:v", "libx264",
                            "-c:a", "aac", str(video)], check=True)
            side = d/"side camera.mp4"
            side.write_bytes(video.read_bytes())
            for name, shift in [("primary", 0), ("second", 15), ("third", -6)]:
                write_srt([(a+shift, a+shift+20, text) for a, text in
                           [(10, "A unique test"), (40, "Another phrase"), (70, "Final cue")]],
                          d/f"{name}.srt")
            out = d/"new directory"/"project.json"
            cmd = [sys.executable, "-B", str(S/"multicam.py"), video, d/"primary.srt",
                   "--angle", side, d/"second.srt", "--angle", side, d/"third.srt",
                   "--every", "1", "-o", out]
            subprocess.run(cmd, check=True, capture_output=True)
            project = json.loads(out.read_text())
            clips = validate(project, out.parent)["clips"]
            self.assertEqual([c["volume"] for c in clips], [1, 0, 0])
            self.assertEqual([c["offset"] for c in clips], [0, 1.5, 1.8])
            self.assertEqual(clips[0]["duration"], 4)
            self.assertTrue(all(not Path(c["path"]).is_absolute() for c in project["clips"]))
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            explicit = cmd[:-4]+["--switch", "1", ".5", "2", "--nudge", "1", "-0.1",
                                 "-o", d/"explicit.json"]
            subprocess.run(explicit, check=True, capture_output=True)
            cut = json.loads((d/"explicit.json").read_text())["clips"][1]
            self.assertEqual((cut["at"], cut["offset"], cut["duration"]), (.5, .9, 1.5))
            result = subprocess.run(cmd[:-4]+["--switch", "1", "3", "4", "-o", d/"bad.json"],
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((d/"bad.json").exists())
