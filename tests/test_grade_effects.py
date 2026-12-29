"""Measure optical and temporal effects on decoded, synthetic, constant frames."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageStat

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import grade


class GradeEffects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="reel effects ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root/"gray take.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=gray:s=192x128:r=25:d=0.4", "-c:v", "libx264",
                        str(self.source)], check=True)

    def test_motion_and_lut(self):
        cube = self.root/"look.cube"
        cube.write_text("LUT_3D_SIZE 2\n" + "0 1 0\n"*8)
        out = self.root/"print.mp4"
        subprocess.run([sys.executable, "-B", str(SCRIPTS/"grade.py"), "apply", str(self.source),
                        "--grain", "0.8", "--vignette", "0.5", "--distortion", "-0.15",
                        "--lut", str(cube), "--lut-mix", "0.3", "-o", str(out)],
                       check=True, stdout=subprocess.DEVNULL)
        buf = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(out), "-vf",
                                       "extractplanes=y", "-f", "rawvideo", "-"])
        size = 192*128
        self.assertEqual(len(buf), size*10)
        # Camera and source are stationary. A texture fixed to the frame would fail.
        for start in range(size, len(buf), size):
            pairs = zip(buf[start-size:start], buf[start:start+size])
            self.assertGreater(sum(abs(a-b) for a,b in pairs)/size, 5)

    def test_optics_and_intensity(self):
        def sample(label, **settings):
            out = grade.process(self.source, self.root/(label+".png"), settings, self.root, .04)
            with Image.open(out) as image:
                self.assertAlmostEqual(image.getpixel((1,1))[0], 128, delta=4)
                return image.crop((192,0,384,128))
        vignette = sample("vignette", vignette=.75)
        self.assertGreater(vignette.getpixel((96,64))[0] - vignette.getpixel((1,1))[0], 60)
        distorted = sample("lens", distortion=.35)
        self.assertLess(distorted.getpixel((1,1))[0], 8)
        self.assertAlmostEqual(distorted.getpixel((96,64))[0], 128, delta=4)
        subtle = ImageStat.Stat(sample("light", grain=.2)).stddev[0]
        strong = ImageStat.Stat(sample("strong", grain=.8)).stddev[0]
        self.assertGreater(strong, 2 * subtle)
        self.assertGreater(subtle, 1)
        for key, value in (("grain",1.01), ("grain",True), ("vignette",-1), ("distortion",-.51)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                grade.normalize({key:value})


if __name__ == "__main__":
    unittest.main()
