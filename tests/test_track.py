"""Track a synthetic moving target and inspect the alpha channel at both ends."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Apple Vision")
class ObjectTrack(unittest.TestCase):
    def test_title_and_mask_follow_object(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=480x320:r=30:d=1",
                            "-f", "lavfi", "-i", "testsrc=s=96x96:r=30:d=1", "-filter_complex",
                            "overlay=x=96+4*t*30:y=64", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "rolling box.mp4"], cwd=root, check=True)
            command = [sys.executable, "-B", str(S/"track.py"), "rolling box.mp4", "--label", "Test",
                       "--blur", "--box", ".2", ".2", ".2", ".3", "-o", "new project"]
            subprocess.run(command, cwd=root, check=True, stdout=subprocess.DEVNULL, timeout=90)
            folder = root/"new project"
            project = json.loads((folder/"project.json").read_text())
            self.assertEqual(project["clips"][0]["path"], "../rolling box.mp4")
            self.assertEqual(project["clips"][1]["volume"], 0)
            keys = project["clips"][2]["keyframes"]
            self.assertEqual(len(keys), 30)
            self.assertAlmostEqual(keys[0]["x"], .3)
            self.assertAlmostEqual(keys[-1]["x"], .54, delta=.055)
            out = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(folder/"blur.mov"),
                                           "-vf", "alphaextract", "-f", "rawvideo",
                                           "-pix_fmt", "gray", "pipe:1"])
            self.assertEqual(len(out), 30*480*320)
            for i, inside, outside in [(0,144,260), (29,260,144)]:
                row = (i*320 + 112) * 480
                self.assertGreater(out[row+inside], 230)
                self.assertLess(out[row+outside], 20)
            again = subprocess.run(command, cwd=root, capture_output=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertIn(b"new output directory", again.stderr)


if __name__ == "__main__":
    unittest.main()
