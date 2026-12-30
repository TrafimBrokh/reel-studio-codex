"""Offline series references, editable artwork and explicit cover delivery."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageChops, ImageColor

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import cover_reference
from cover_select import select, verify_selection


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class CoverSeries(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.frame = self.root / "frame-01.png"
        Image.new("RGB", (1080, 1920), "#213040").save(self.frame)
        # A previous release's recipe, without any series matching fields.
        self.source = self.root / "source.json"
        self.recipe = dict(coverVersion=1, title="Night flight", series="Pilot",
                           accent="#FA9518", font=None, variants=[
                               dict(style=style, frame=self.frame.name, at=1.25, box=None)
                               for style in ("editorial", "bold", "minimal")])
        write(self.source, self.recipe)
        self.reference = self.root / "серия 1.json"
        self.settings = dict(style="minimal", position="top", tilt=-8,
                             accent="#34DC98", series="Day 3")
        write(self.reference, self.settings)

    def keep_style(self, style):
        chosen = [v for v in self.recipe["variants"] if v["style"] == style]
        write(self.source, dict(self.recipe, variants=chosen))

    def invoke(self, script, name, *args, fail=False):
        out = self.root / name
        existed = out.exists()
        result = subprocess.run([sys.executable, "-B", S / script, *args, "--out", out],
                                cwd=self.root, capture_output=True, text=True, timeout=60)
        if fail:
            self.assertGreater(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            if not existed:
                self.assertFalse(out.exists())
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def render(self, name, *args, source=None, fail=False):
        return self.invoke("covers.py", name, "--source", source or self.source,
                           "--no-vision", *args, fail=fail)

    def assert_sticker(self, folder, *, top, counterclockwise):
        with Image.open(self.frame) as original, Image.open(folder / "cover-minimal.png") as cover:
            delta = ImageChops.difference(original, cover)
        box = delta.getbbox()
        self.assertIsNotNone(box)
        self.assertGreaterEqual(box[1], 420 if top else 960)
        self.assertLessEqual(box[3], 960 if top else 1500)
        # Compare the upper edges on each side of the centered, single-line sticker.
        left = delta.crop((0, 0, 540, 1920)).getbbox()
        right = delta.crop((540, 0, 1080, 1920)).getbbox()
        if counterclockwise:
            self.assertGreater(left[1], right[1])
        else:
            self.assertLess(left[1], right[1])

    def test_reference_replay_is_portable_and_renders_the_requested_sticker(self):
        first = self.render("episode one", "--match", self.reference)
        self.assertFalse((first / "cover.png").exists())
        self.assert_sticker(first, top=True, counterclockwise=False)
        report = read(first / "covers.json")
        self.assertEqual(report["match"]["differences"], [])
        self.assertIn("accent", report["match"]["ignored"])
        self.assertEqual(report["match"]["tiltDelta"], 0)
        saved = read(first / "source.json")
        self.assertEqual(saved["match"], self.settings)
        self.assertEqual(saved["series"], "Day 3")
        self.assertNotIn(str(self.root), json.dumps(saved))
        self.reference.unlink()
        replay = self.render("replay", source=first / "source.json")
        for variant in report["variants"]:
            file = variant["file"]
            self.assertEqual((replay / file).read_bytes(), (first / file).read_bytes())
        second = self.render("episode two", "--match", first / "covers.json",
                             "--position", "bottom", "--tilt", "8", "--sticker", "NORTH")
        report = read(second / "covers.json")
        comparison = report["match"]
        self.assertCountEqual(comparison["differences"], ["position", "tilt", "series"])
        self.assertEqual(comparison["tiltDelta"], 16)
        sticker = next(v for v in report["variants"] if v["style"] == "minimal")
        self.assertEqual((sticker["text"], sticker["series"]), ("NORTH", ""))
        self.assert_sticker(second, top=False, counterclockwise=True)

    def test_reference_image_is_upright_and_used_only_for_preview(self):
        self.keep_style("minimal")
        image = self.root / "previous.jpg"
        previous = Image.new("RGB", (320, 180), "red")
        previous.paste("blue", (160, 0, 320, 180))
        exif = previous.getexif()
        exif[274] = 6  # A clockwise rotation puts the red half at the top.
        previous.save(image, exif=exif)
        write(self.reference, dict(self.settings, font="Arial"))
        out = self.render("compare", "--match", self.reference, "--reference-image", image)
        with Image.open(out / "match-preview.jpg") as board:
            self.assertEqual(board.format, "JPEG")
            self.assertGreater(board.getpixel((board.width // 4, board.height // 3))[0], 220)
            self.assertGreater(board.getpixel((board.width // 4, 2 * board.height // 3))[2], 220)
            right = board.getpixel((3 * board.width // 4, 2 * board.height // 3))
            self.assertLess(max(right), 100)
        self.assertFalse((out / image.name).exists())
        self.assertEqual(read(out / "source.json")["font"]["family"], "Arial")
        image.unlink()
        replay = self.render("alone", source=out / "source.json")
        self.assertFalse((replay / "match-preview.jpg").exists())
        self.assertEqual((replay / "cover-minimal.png").read_bytes(),
                         (out / "cover-minimal.png").read_bytes())

    def test_brand_and_explicit_accent_change_bold_pixels(self):
        self.keep_style("bold")
        write(self.reference, dict(self.settings, style="bold"))
        for label, args, expected in (("matched", [], "#34DC98"),
                                      ("brand", ["--brand", "lagoon"], "#7EF6C8"),
                                      ("manual", ["--brand", "lagoon", "--accent", "#F5D881"], "#F5D881")):
            with self.subTest(label=label):
                out = self.render(label, "--match", self.reference, *args)
                comparison = read(out / "covers.json")["match"]
                self.assertIn("tilt", comparison["ignored"])
                self.assertEqual(comparison["actual"]["accent"], expected)
                self.assertEqual("accent" in comparison["differences"], label != "matched")
                with Image.open(out / "cover-bold.png") as cover:
                    counts = {rgb: n for n, rgb in cover.getcolors(65536)}
                    self.assertGreater(counts.get(ImageColor.getrgb(expected), 0), 1000)

    def test_invalid_reference_and_controls_leave_no_release(self):
        self.keep_style("minimal")
        link = self.root / "alias.json"
        link.symlink_to(self.reference)
        self.render("invalid", "--match", link, fail=True)
        link.unlink()
        link.symlink_to(self.frame)
        for bad_image in (link, self.reference):
            self.render("invalid", "--match", self.reference,
                        "--reference-image", bad_image, fail=True)
        valid = self.reference.read_bytes()
        for raw in (b" " * (256 * 1024) + valid, b'{"tilt": 0, ' + valid[1:]):
            self.reference.write_bytes(raw)
            self.render("invalid", "--match", self.reference, fail=True)
        for flags in (("--tilt", "nan"), ("--tilt", "12.5"), ("--sticker", "x" * 73)):
            with self.subTest(flags=flags):
                self.render("invalid", *flags, fail=True)
        for fields in (dict(tilt=True), dict(position="middle"), dict(style="../bold"),
                       dict(accent="orange"), dict(series="x" * 33), dict(extra=1),
                       dict(font="../font.ttf"), dict(series="bad\nlabel")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                write(self.reference, dict(self.settings, **fields))
                cover_reference.load(self.reference)
        write(self.reference, self.settings)
        self.keep_style("editorial")
        self.render("missing style", "--match", self.reference, fail=True)

    def test_legacy_recipe_and_explicit_selection(self):
        release = self.render("legacy")
        self.assertFalse((release / "cover.png").exists())
        report = release / "covers.json"
        reason = "Clean title at phone size"
        selected = self.invoke("cover_select.py", "delivery", report, "--style", "bold",
                               "--reason", reason)
        expected = (release / "cover-bold.png").read_bytes()
        self.assertEqual((selected / "cover.png").read_bytes(), expected)
        decision = read(selected / "decision.json")
        self.assertEqual(verify_selection(selected), decision)
        self.assertEqual(decision["sha256"], hashlib.sha256(expected).hexdigest())
        self.assertEqual((decision["style"], decision["at"], decision["reason"]),
                         ("bold", 1.25, reason))
        self.assertEqual((decision["title"], decision["series"]), ("Night flight", "Pilot"))
        self.assertTrue(decision["provenance"]["imageHashChecked"])
        reused = self.render("next", "--match", selected / "decision.json", "--title", "Sunrise")
        self.assertEqual(read(reused / "covers.json")["match"]["differences"], [])
        self.assertEqual(read(reused / "source.json")["title"], "Sunrise")
        self.invoke("cover_select.py", "delivery", report, "--style", "minimal", fail=True)
        self.assertEqual(verify_selection(selected), decision)
        (release / "cover-bold.png").write_bytes(self.frame.read_bytes())
        self.invoke("cover_select.py", "tampered", report, "--style", "bold", fail=True)
        write(release / "source.json", dict(self.recipe, title="Edited without rendering"))
        self.invoke("cover_select.py", "stale", report, "--style", "minimal", fail=True)
        (selected / "cover.png").write_bytes((release / "cover-minimal.png").read_bytes())
        with self.assertRaises(ValueError):
            verify_selection(selected)

    def test_reject_ambiguous_or_unsafe_selections(self):
        folder = self.root / "prior render"
        folder.mkdir()
        report = folder / "covers.json"
        art = folder / "cover-bold.png"
        art.write_bytes(self.frame.read_bytes())
        variant = dict(style="bold", file=art.name, at=1.25)
        write(report, dict(variants=[variant]))
        legacy = self.invoke("cover_select.py", "prior", report, "--style", "bold")
        self.assertFalse(verify_selection(legacy)["provenance"]["imageHashChecked"])
        self.invoke("cover_select.py", "unsafe", report, fail=True)
        self.invoke("cover_select.py", "unsafe", report, "--style", "minimal", fail=True)

        def reject():
            with self.assertRaises(ValueError):
                select(report, "bold", self.root / "unsafe")
            self.assertFalse((self.root / "unsafe").exists())

        report.write_bytes(b'{"variants": [], ' + report.read_bytes()[1:])
        reject()
        for rows in ([variant, variant], [dict(variant, file="../frame-01.png")]):
            write(report, dict(variants=rows))
            reject()
        write(report, dict(variants=[variant]))
        Image.new("RGB", (108, 192)).save(art)
        reject()
        art.unlink()
        art.symlink_to(self.frame)
        reject()


if __name__ == "__main__":
    unittest.main()
