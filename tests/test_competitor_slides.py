"""Offline tests for local carousel review copies and numbered contact sheets."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

from PIL import Image, PngImagePlugin

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from competitor_slides import slides


class CompetitorSlides(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "private output"
        self.out.mkdir()

    def still(self, name, color="red", **options):
        path = self.root / name
        Image.new("RGB", (100, 160), color).save(path, **options)
        return path

    def test_order_and_metadata(self):
        exif = Image.Exif()
        exif[274], exif[270] = 6, "private description"
        jpeg = self.still("z.jpeg", exif=exif, icc_profile=b"private profile")
        info = PngImagePlugin.PngInfo()
        info.add_text("author", "private author")
        png = self.still("a.PNG", "lime", pnginfo=info)
        webp = self.still("b.webp", "blue", lossless=True)
        paths = [jpeg, png, webp]
        before = [p.read_bytes() for p in paths]
        result = slides(paths, self.out, "row-7")
        self.assertEqual(before, [p.read_bytes() for p in paths])
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertEqual(result["sheet"], "row-7-slides.jpg")
        self.assertIsNone(result["note"])
        for i, sample in enumerate(result["samples"], 1):
            self.assertEqual(sample, dict(index=i, file=f"row-7-slide-{i:02}.jpg", note=None))
            copy = self.out / sample["file"]
            self.assertNotIn(b"private", copy.read_bytes())
            with Image.open(copy) as image:
                self.assertEqual(image.format, "JPEG")
                self.assertFalse(image.getexif())
                self.assertEqual(image.size, (160, 100) if i == 1 else (100, 160))
                self.assertGreater(image.getpixel((40, 40))[i - 1], 230)
        with Image.open(self.out / result["sheet"]) as sheet:
            self.assertGreater(sheet.getpixel((172, 212))[0], 230)
            self.assertGreater(sheet.getpixel((504, 212))[1], 230)
            self.assertGreater(sheet.getpixel((172, 660))[2], 230)
            # Numbered labels live below the image bounds.
            self.assertGreater(sheet.crop((12, 412, 332, 448)).getextrema()[1][1], 180)

    def test_transparency_and_size(self):
        path = self.root / "alpha.png"
        Image.new("RGBA", (2560, 640), (255, 0, 0, 0)).save(path)
        result = slides([path], self.out, "one")
        with Image.open(self.out / result["samples"][0]["file"]) as image:
            self.assertEqual(image.size, (1920, 480))
            self.assertGreater(min(image.getpixel((0, 0))), 245)

    def test_sixteen_bit_png_keeps_midtones(self):
        path = self.root / "grey.png"
        Image.new("I;16", (4096, 32), 32768).save(path)
        result = slides([path], self.out, "grey")
        with Image.open(self.out / result["samples"][0]["file"]) as image:
            self.assertAlmostEqual(image.getpixel((0, 0))[0], 128, delta=2)

    def test_corrupt_middle_keeps_numbered_slot(self):
        bad = self.root / "private name.png"
        bad.write_bytes(b"broken")
        result = slides([self.still("red.jpg"), bad, self.still("blue.png", "blue")], self.out, "row")
        self.assertTrue(result["note"])
        self.assertNotIn(bad.name, json.dumps(result))
        self.assertIsNone(result["samples"][1]["file"])
        self.assertTrue(result["samples"][1]["note"])
        self.assertEqual(result["samples"][2]["file"], "row-slide-03.jpg")
        with Image.open(self.out / result["sheet"]) as sheet:
            self.assertLess(max(sheet.getpixel((504, 212))), 80)
            self.assertGreater(sheet.getpixel((172, 660))[2], 230)

    def test_reject_animated_mislabeled_linked_and_oversized_inputs(self):
        animated = self.still("animated.png", save_all=True,
                              append_images=[Image.new("RGB", (100, 160), "blue")])
        disguised = self.still("wrong.jpg", format="PNG")
        linked = self.root / "linked.png"
        linked.symlink_to(self.still("source.png"))
        heavy = self.still("large.png")
        with heavy.open("ab") as stream:
            stream.truncate(24 * 1024**2 + 1)
        paths = [animated, disguised, linked, heavy]
        # Modify just the header so the test itself allocates no oversized bitmaps.
        raw = self.still("tiny.png").read_bytes()
        for w, h in [(8193, 10), (6000, 4100), (100000, 100000)]:
            header = raw[12:16] + struct.pack(">II", w, h) + raw[24:29]
            path = self.root / f"{w}.png"
            path.write_bytes(raw[:12] + header + struct.pack(">I", zlib.crc32(header)) + raw[33:])
            paths.append(path)
        result = slides(paths, self.out, "invalid")
        self.assertIsNone(result["sheet"])
        self.assertEqual(len(result["samples"]), len(paths))
        self.assertTrue(all(s["note"] and s["file"] is None for s in result["samples"]))
        self.assertFalse(list(self.out.iterdir()))

    def test_no_overwrites_or_escape(self):
        source = self.still("sample.jpg")
        for paths, stem in [([], "zero"), ([source] * 21, "too_many"), ([source], "../escape")]:
            self.assertIsNone(slides(paths, self.out, stem)["sheet"])
        alias = self.root / "alias"
        alias.symlink_to(self.out)
        self.assertIsNone(slides([source], alias, "linked")["sheet"])
        self.assertFalse(list(self.root.glob("escape*")))
        self.assertFalse(list(self.out.iterdir()))
        copy = self.out / "row-slide-01.jpg"
        sheet = self.out / "row-slides.jpg"
        copy.write_bytes(b"keep")
        sheet.symlink_to(copy)
        result = slides([source, source], self.out, "row")
        self.assertEqual(copy.read_bytes(), b"keep")
        self.assertTrue(sheet.is_symlink())
        self.assertIsNone(result["sheet"])
        self.assertIsNone(result["samples"][0]["file"])
        self.assertTrue(result["samples"][1]["file"])

    def test_twenty_slides(self):
        result = slides([self.still("still.png")] * 20, self.out, "full")
        self.assertEqual(result["samples"][-1]["file"], "full-slide-20.jpg")
        with Image.open(self.out / result["sheet"]) as sheet:
            sheet.verify()


if __name__ == "__main__":
    unittest.main()
