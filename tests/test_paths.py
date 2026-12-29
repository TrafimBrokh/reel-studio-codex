"""Offline regression tests for animated path masks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from paths import PathMask
from project import media_info


def box(x):
    return [[x, 0], [x+.25, 0], [x+.25, 1], [x, 1]]


class Paths(unittest.TestCase):
    def test_interpolation_and_existing_alpha(self):
        mask = PathMask([{"t": .1, "points": box(0)}, {"t": .3, "points": box(.5)}])
        alpha = Image.new("L", (64, 64), 100)
        self.assertEqual(mask(alpha, 0).getpixel((8, 24)), 100)
        self.assertEqual(mask(alpha, .2).getpixel((24, 24)), 100)
        self.assertEqual(mask(alpha, .2).getpixel((8, 24)), 0)
        self.assertEqual(mask(alpha, 1).getpixel((40, 24)), 100)
        for t, points in ((1, box(.5)), (2, box(.5)[:-1]), (2, [[0, 0]]*2), (float("nan"), box(0))):
            with self.assertRaises(ValueError):
                PathMask([{"t": 1, "points": box(0)}, {"t": t, "points": points}])

    def test_curve_handles(self):
        mask = PathMask([{"t": 0, "points": [[0,.5,0,.5,0,0], [1,.5,1,0,1,.5], [1,1], [0,1]]}])
        matte = mask(Image.new("L", (64, 64), 255), 0)
        self.assertEqual(matte.getpixel((32, 16)), 255)
        self.assertEqual(matte.getpixel((32, 3)), 0)

    def test_sound_and_moving_alpha(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source clip.mp4", Path(tmp)/"layer.mov"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:r=30",
                            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "0.3",
                            "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
            data = {"keyframes": [{"t": 0, "points": box(0)}, {"t": .2, "points": box(.5)}]}
            path = Path(tmp)/"path.json"
            path.write_text(json.dumps(data))
            cmd = [sys.executable, "-B", str(SCRIPTS/"paths.py"), str(src), "--path", str(path),
                   "--out", str(dst)]
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            meta = media_info(dst)
            self.assertTrue(meta["alpha"] and meta["audio"])
            self.assertAlmostEqual(meta["duration"], .3, delta=.01)
            matte = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(dst),
                                             "-vf", "alphaextract", "-f", "rawvideo",
                                             "-pix_fmt", "gray", "pipe:1"])
            self.assertEqual(len(matte), 9*64*64)
            for frame, x in [(0, 8), (3, 24), (6, 40)]:
                self.assertGreater(matte[frame*4096 + 64*32 + x], 230)
                self.assertLess(matte[frame*4096 + 64*32 + 58], 24)
