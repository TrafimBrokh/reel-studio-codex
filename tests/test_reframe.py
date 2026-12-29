"""Inspect crop geometry, subject continuity, rendered pans and empty Vision samples."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from reframe import selected_faces, motion


class Reframe(unittest.TestCase):
    def test_select_and_smooth(self):
        a = [.1, .2, .2, .2, .98]
        b = [.7, .2, .1, .1, .9]
        c = [.15, .2, .2, .2, .96]
        picks = selected_faces([[a, b], [b], [b, c]], .1)
        self.assertEqual([p["x"] for p in picks], [.1, .15])
        self.assertAlmostEqual(selected_faces([[a, b]], .1, .8)[0]["x"], .7)
        raw = motion(picks, (1920,1080), (1080,1920), 1, 1, 0)
        smooth = motion(picks, (1920,1080), (1080,1920), 1, 1, .4)
        self.assertLess(smooth["x"], raw["x"])
        self.assertEqual(raw["y"], .5)
        self.assertAlmostEqual(raw["scale"], (16/9)**2)
        with self.assertRaises(ValueError):
            motion(picks, (1920,1080), (1080,1920), 1, 2, 0)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Vision")
    def test_face_absence_and_path_render(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=red:s=320x180:r=30:d=0.5",
                            "-vf", "drawbox=x=160:y=0:w=160:h=180:color=blue:t=fill", "two colors.mp4"],
                           cwd=root, check=True)
            command = [sys.executable, "-B", str(S/"reframe.py"), "two colors.mp4",
                       "--size", "90x160", "--out", "edit"]
            run = subprocess.run(command, cwd=root, capture_output=True, timeout=90)
            self.assertIn(b"No reliable face found", run.stderr)
            self.assertFalse((root/"edit").exists())
            frames = [dict(t=i*.4, x=x, y=.3, width=.1, height=.15) for i,x in enumerate([0,.9])]
            (root/"boxes.json").write_text(json.dumps(dict(fps=30, offset=0, frames=frames)))
            subprocess.run(command+["--path", "boxes.json"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            subprocess.run([sys.executable, "-B", str(S/"timeline.py"), "render",
                            "edit/project.json", "--out", "output"], cwd=root, check=True,
                           stdout=subprocess.DEVNULL)
            frames = subprocess.check_output(["ffmpeg", "-v", "error", "-i", "output/export.mp4",
                                              "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"], cwd=root)
            n = 90*160*3
            self.assertEqual(len(frames), 15*n)
            for x in (4,45,85):
                idx = (80*90+x)*3
                self.assertGreater(frames[idx], 220)
                self.assertGreater(frames[-n+idx+2], 220)


if __name__ == "__main__":
    unittest.main()
