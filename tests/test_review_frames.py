"""Verify the JPEGs from v1 review, including the frame immediately before a cut."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REEL = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/reel.py"


class ReviewFrames(unittest.TestCase):
    def test_exact_cut_and_insert_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            # Alternating white and black frames expose a one-frame seek error.
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=black:s=64x64:r=30:d=3", "-vf",
                            "drawbox=color=white:t=fill:enable='not(mod(n,2))'",
                            "-c:v", "libx264", "export.mp4"], cwd=root, check=True)
            # Frame 62 starts at 2.066666... s. Seeking to 2.067 skips to frame 63.
            plan = {"keep": [[0, 2.1], [3, 3.9]], "inserts": [{"at": 8/30, "duration": .5}]}
            (root/"plan.json").write_text(json.dumps(plan))
            subprocess.run([sys.executable, "-B", str(REEL), "review", "export.mp4",
                            "--plan", "plan.json", "-o", "check"], cwd=root, check=True,
                           stdout=subprocess.DEVNULL)
            frames = json.loads((root/"check/review.json").read_text())["frames"]
            indices = [round(frame["seconds"]*30) for frame in frames]
            self.assertTrue({7, 8, 22, 23, 62, 63, 64, 89}.issubset(indices), indices)
            self.assertEqual(indices, sorted(set(indices)))
            for index, frame in zip(indices, frames):
                with self.subTest(index=index), Image.open(root/"check"/frame["file"]) as image:
                    self.assertAlmostEqual(frame["seconds"], index/30, places=5)
                    self.assertEqual(image.convert("L").getpixel((10, 10)) > 128, index % 2 == 0)


if __name__ == "__main__":
    unittest.main()
