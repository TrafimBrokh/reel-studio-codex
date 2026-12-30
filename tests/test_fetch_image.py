"""Exercise the local still-image workflow offline with synthetic files."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, PngImagePlugin


SCRIPT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/fetch-image.py"


class LocalImages(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="image project ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.out = self.root / "ready to review"
        self.png = self.root / "private original.png"
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "private caption")
        Image.new("RGBA", (90, 60), (40, 20, 10, 128)).save(self.png, pnginfo=info)

    def invoke(self, *files, kind="image", rights="owned", source="Demo kit", credit="Demo studio",
               reject=False):
        before = set(self.root.iterdir())
        args = [sys.executable, "-B", SCRIPT, "local", *files, "--kind", kind, "--source", source,
                "--out", self.out.name]
        if rights is not None:
            args.extend(["--rights", rights])
        if credit is not None:
            args.extend(["--credit", credit])
        result = subprocess.run(args, cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, 2 if reject else 0, result.stderr)
        if reject:
            self.assertEqual(set(self.root.iterdir()), before, "failed import left files behind")
            return result.stderr
        manifest = json.loads((self.out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads(result.stdout), manifest)
        return manifest

    def test_private_batch_provenance_rotation_and_transparency(self):
        photo = self.root / "sideways.jpg"
        exif = Image.Exif()
        exif[274] = 6  # Rotate 90 degrees clockwise.
        exif[315] = "private name"
        Image.new("RGB", (72, 96), "teal").save(photo, exif=exif)
        webp = self.root / "still.webp"
        Image.new("RGB", (48, 48), "coral").save(webp)
        sources = [self.png, photo, webp]
        hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in sources]
        doc = self.invoke(*(path.name for path in sources))
        self.assertEqual(doc["kind"], "image")
        self.assertEqual(doc["rights"], "owned")
        self.assertEqual(doc["source"], "Demo kit")
        self.assertEqual(doc["credit"], "Demo studio")
        self.assertNotIn(str(self.root), json.dumps(doc))
        self.assertNotIn(self.png.name, json.dumps(doc))
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)
        for path in self.out.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(doc["contactSheet"], "contact-sheet.png")
        with Image.open(self.out / doc["contactSheet"]) as sheet:
            self.assertEqual(sheet.format, "PNG")
            sheet.load()
        self.assertEqual(len(doc["images"]), 3)
        self.assertEqual([row["sourceFormat"] for row in doc["images"]], ["PNG", "JPEG", "WEBP"])
        self.assertEqual([row["hasAlpha"] for row in doc["images"]], [True, False, False])
        for index, (row, size) in enumerate(zip(doc["images"], [(90, 60), (96, 72), (48, 48)])):
            self.assertEqual(row["file"], f"image-{index + 1:02d}.png")
            path = self.out / row["file"]
            self.assertEqual((row["width"], row["height"]), size)
            self.assertEqual(row["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(row["sourceSha256"], hashes[index])
            self.assertEqual(hashlib.sha256(sources[index].read_bytes()).hexdigest(), hashes[index])
            with Image.open(path) as image:
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.size, size)
                self.assertFalse(image.getexif())
                self.assertNotIn("Comment", image.info)
                if index == 0:
                    self.assertEqual(image.getpixel((0, 0)), (40, 20, 10, 128))

    def test_screenshot_public_source_without_credit(self):
        url = "https://example.org/demo"
        doc = self.invoke(self.png, kind="screenshot", source=url, credit=None, rights="permitted")
        self.assertEqual((doc["kind"], doc["source"], doc["rights"]), ("screenshot", url, "permitted"))

    def test_batch_size_and_order(self):
        files = []
        for i in range(25):
            path = self.root / f"logo {25 - i}.png"
            Image.new("RGB", (36, 36), (i, 40, 100)).save(path)
            files.append(path)
        self.invoke(*files, kind="logo", reject=True)
        doc = self.invoke(*files[:24], kind="logo", rights="licensed")
        self.assertEqual([row["sourceSha256"] for row in doc["images"]],
                         [hashlib.sha256(path.read_bytes()).hexdigest() for path in files[:24]])

    def test_required_rights_and_clean_provenance(self):
        for options in (dict(rights=None), dict(source="  "), dict(credit="one\ntwo"),
                        dict(source="https://demo:private@example.org/image"),
                        dict(source="https://example.org:private/image"),
                        dict(source="https://example.org/image?token=private"),
                        dict(source="https://example.org/image#private")):
            with self.subTest(options=options):
                error = self.invoke(self.png, reject=True, **options)
                self.assertNotIn("private", error)

    def test_mixed_batch_rejects_spoofs_animation_and_oversize(self):
        spoof = self.root / "page.png"
        spoof.write_bytes(b"<html>not an image</html>")
        animated = self.root / "animation.png"
        Image.new("RGB", (40, 40), "red").save(
            animated, save_all=True, append_images=[Image.new("RGB", (40, 40), "blue")])
        oversized = self.root / "large.png"
        oversized.write_bytes(self.png.read_bytes())
        with oversized.open("ab") as target:
            target.truncate(32 * 1024 * 1024 + 1)
        too_many_pixels = self.root / "pixels.png"
        Image.new("1", (4800, 5001)).save(too_many_pixels)
        for bad in (spoof, animated, oversized, too_many_pixels):
            with self.subTest(file=bad.name):
                self.invoke(self.png, bad, reject=True)

    def test_no_follow_or_overwrite(self):
        alias = self.root / "alias.png"
        alias.symlink_to(self.png)
        self.invoke(alias, reject=True)
        self.out.symlink_to("missing", target_is_directory=True)
        self.invoke(self.png, reject=True)
        self.assertTrue(self.out.is_symlink())
        self.out.unlink()
        self.out.mkdir()
        marker = self.out / "manifest.json"
        marker.write_text("existing", encoding="utf-8")
        self.invoke(self.png, reject=True)
        self.assertEqual(list(self.out.iterdir()), [marker])
        self.assertEqual(marker.read_text(encoding="utf-8"), "existing")


if __name__ == "__main__":
    unittest.main()
