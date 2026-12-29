"""Offline regression tests for alpha edge adjustments."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageFilter

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from alpha import Controls, expand
from project import media_info


class MatteControls(unittest.TestCase):
    def test_exact_morphology(self):
        image = Image.frombytes("L", (32, 32), bytes(i*101 % 251 for i in range(1024)))
        for pixels in (1, 2, 4, 5, 6, 9):
            for sign, kernel in ((1, ImageFilter.MaxFilter), (-1, ImageFilter.MinFilter)):
                expected = image.filter(kernel(2*pixels+1))
                self.assertEqual(expand(image, pixels*sign).tobytes(), expected.tobytes())

    def test_animated_controls(self):
        controls = Controls([{"t": .5, "expand": 3}, {"t": 1, "opacity": .5}], opacity=0)
        self.assertAlmostEqual(controls.value("opacity", .5), .25)
        self.assertEqual(controls.value("expand", 2), 3)
        mask = Image.new("L", (32, 32))
        mask.paste(255, (8, 8, 24, 24))
        self.assertEqual(controls(mask, 1).getpixel((5, 5)), 128)
        self.assertEqual(controls(mask, 1).getpixel((4, 5)), 0)
        soft = Controls([], feather=2, invert=True)(mask, 0)
        self.assertTrue(0 < soft.getpixel((8, 16)) < soft.getpixel((7, 16)) < 255)
        for key in ({"t": 0}, {"t": 1, "x": 1}, {"t": 1, "feather": -1},
                    {"t": 1, "opacity": 2}, {"t": 0, "expand": float("inf")}):
            with self.assertRaises(ValueError):
                Controls([key])

    def test_real_alpha_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source.mov", Path(tmp)/"soft edges.mov"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=red@0.25:s=64x64:r=30:d=0.2,format=yuva444p10le",
                            "-c:v", "prores_ks", "-profile:v", "4", str(src)], check=True)
            cmd = [sys.executable, "-B", str(SCRIPTS/"alpha.py"), str(src), "--invert",
                   "--opacity", ".5", "--out", str(dst)]
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
            self.assertTrue(media_info(dst)["alpha"])
            matte = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(dst), "-vf",
                                             "alphaextract", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"])
            self.assertEqual(len(matte), 6*64*64)
            self.assertAlmostEqual(matte[1024], 96, delta=3)
            opaque = Path(tmp)/"opaque.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-pix_fmt", "yuv420p",
                            "-c:v", "libx264", str(opaque)], check=True)
            result = subprocess.run(cmd[:3] + [str(opaque), "-o", str(Path(tmp)/"bad.mov")],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("alpha channel", result.stderr)
