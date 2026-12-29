"""Check grading against real decoded frames and audio streams."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import grade


class ColorGrade(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="reel color ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root/"gray source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=c=gray:size=96x64:rate=30:duration=0.4", "-f", "lavfi", "-i",
                        "anullsrc=d=0.4", "-c:v", "libx264", "-c:a", "aac", str(self.src)], check=True)

    def test_preview_and_controls(self):
        out = self.root/"exposure.png"
        subprocess.run([sys.executable, "-B", str(SCRIPTS/"grade.py"), "preview", str(self.src),
                        "--out", str(out), "--at", "0.1", "--exposure", "1",
                        "--contrast", "1.1", "--shadows", "0.2", "--highlights", "-0.2",
                        "--temperature", "0.5", "--tint", "0.1", "--saturation", "1.1",
                        "--curve", "0/0 0.6/0.64 1/1", "--red", "0/0 1/1"],
                       check=True, stdout=subprocess.DEVNULL)
        with Image.open(out) as image:
            self.assertEqual(image.size, (192,64))
            before = image.getpixel((40,32))
            after = image.getpixel((140,32))
            self.assertGreater(after[0], before[0]+30)
            self.assertGreater(after[0], after[2]+20)

    def test_cube_and_video(self):
        # A constant green LUT with a filename containing FFmpeg filter punctuation.
        lut = self.root/"green,'1:2.cube"
        lut.write_text("LUT_3D_SIZE 2\n"+"0 1 0\n"*8)
        out = self.root/"final.mp4"
        g = {"preset":"portrait", "lut":lut.name}
        grade.process(self.src, out, g, self.root)
        self.assertTrue(grade.media_info(out)["audio"])
        check = grade.process(out, self.root/"png.png", {}, self.root, 0)
        with Image.open(check) as image:
            r, green, b = image.getpixel((40, 30))
            self.assertGreater(green, max(r, b)+160)
        with self.assertRaises(FileExistsError):
            grade.process(self.src, out, {}, self.root)

    def test_invalid_controls(self):
        for bad in [{"contrast":3}, {"curve":"0/0 1/1,negate"}, {"tint":float("nan")},
                    {"red":"0.5/0 0.4/1"}, {"preset":"custom"}, {"raw":"null"}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                grade.normalize(bad)


if __name__ == "__main__":
    unittest.main()
