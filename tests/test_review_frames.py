"""Verify the JPEGs from review, including the frame immediately before a cut."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REEL = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/reel.py"


class ReviewFrames(unittest.TestCase):
    def test_sixty_fps_review(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                            "color=black:s=64x64:r=60:d=0.5","-c:v","libx264","a.mp4"],
                           cwd=root,check=True)
            data = {"version":2,"fps":60,"clips":[{"at":5/60,"duration":12/60}]}
            (root/"p.json").write_text(json.dumps(data))
            subprocess.run([sys.executable,"-B",str(REEL),"review","a.mp4","--plan","p.json",
                            "-o","review"],cwd=root,check=True,stdout=subprocess.DEVNULL)
            frames = json.loads((root/"review/review.json").read_text())["frames"]
            self.assertTrue({4,5,16,17,29} <= {round(r["seconds"]*60) for r in frames})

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

    def test_layer_boundaries_and_motion_with_offline_media(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = {"version": 2, "fps": 30, "clips": [
                {"id": "overlay", "kind": "video", "path": "offline.mov", "track": 1,
                 "at": 4/30, "duration": 13/30, "keyframes": [{"t": 6/30, "scale": .5}]}]}
            (root/"project.json").write_text(json.dumps(project))
            for fmt, codec in (("webm", "libvpx-vp9"), ("mp4", "libx264")):
                with self.subTest(fmt=fmt):
                    video = f"example.{fmt}"
                    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                    "color=black:s=64x64:r=30:d=1", "-vf",
                                    "drawbox=color=white:t=fill:enable='not(mod(n,2))'",
                                    "-c:v", codec, video], cwd=root, check=True)
                    subprocess.run([sys.executable, "-B", str(REEL), "review", video,
                                    "--plan", "project.json", "-o", fmt], cwd=root,
                                   check=True, stdout=subprocess.DEVNULL)
                    frames = json.loads((root/fmt/"review.json").read_text())["frames"]
                    indices = {round(frame["seconds"]*30) for frame in frames}
                    self.assertTrue({3, 4, 10, 16, 17, 29}.issubset(indices))
                    for frame in frames:
                        i = round(frame["seconds"]*30)
                        with Image.open(root/fmt/frame["file"]) as image:
                            self.assertEqual(image.convert("L").getpixel((10, 10)) > 128,
                                             i % 2 == 0, (fmt, i))


if __name__ == "__main__":
    unittest.main()
