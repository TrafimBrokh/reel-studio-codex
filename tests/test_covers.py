"""Offline CLI coverage for automatic, pinned and editable covers."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

CLI = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts/covers.py"


class Covers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        video = self.root/"short clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=180x320:rate=10:duration=1", "-threads", "1",
                        "-c:v", "mpeg4", video], check=True, timeout=30)
        self.options = [video, "--title", "Demo", "--series", "One", "--samples", "4"]

    def invoke(self, out, *options, fail=False):
        result = subprocess.run([sys.executable, "-B", CLI, *options, "--out", out,
                                 "--no-vision"], cwd=self.root, capture_output=True,
                                text=True, timeout=90)
        if fail:
            self.assertGreater(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def check_images(self, out):
        previews = set()
        for style in ("editorial", "bold", "minimal"):
            with Image.open(out/f"cover-{style}.png") as cover:
                self.assertEqual(cover.format, "PNG")
                self.assertEqual(cover.size, (1080, 1920))
                previews.add(cover.convert("RGB").resize((54, 96)).tobytes())
        self.assertEqual(len(previews), 3, "Expected visually distinct cover designs")
        with Image.open(out/"mobile.jpg") as sheet:
            self.assertEqual(sheet.format, "JPEG")
            self.assertEqual(sheet.size, (1080, 1848))
            sheet.load()

    def test_auto_and_no_overwrite(self):
        out = self.root/"cover set"
        self.invoke(out, *self.options)
        self.check_images(out)
        report = json.loads((out/"covers.json").read_bytes())
        ranked = report["ranking"]
        self.assertEqual(len(ranked), 4)
        self.assertEqual(ranked, sorted(ranked, key=lambda row: -row["score"]))
        self.assertTrue((out / report["candidates"]).is_file())
        timestamps = {row["at"] for row in ranked}
        self.assertTrue(all(0 <= at < 1 for at in timestamps))
        self.assertTrue(all(0 <= row["score"] <= 100 for row in ranked))
        self.assertCountEqual([v["style"] for v in report["variants"]],
                              ["editorial", "bold", "minimal"])
        for variant in report["variants"]:
            self.assertIn(variant["at"], timestamps)
            self.assertEqual(variant["file"], f"cover-{variant['style']}.png")
        source = (out/"source.json").read_bytes()
        data = json.loads(source)
        self.assertEqual((data["title"], data["series"]), ("Demo", "One"))
        self.invoke(out, *self.options, "--at", "0.4", fail=True)
        self.assertEqual((out/"source.json").read_bytes(), source)

    def test_pin_and_edit(self):
        original = self.root/"first"
        revised = self.root/"second"
        self.invoke(original, *self.options, "--at", "0.4")
        path = original/"source.json"
        source = json.loads(path.read_bytes())
        self.assertEqual([v["at"] for v in source["variants"]], [0.4] * 3)
        for variant in source["variants"]:
            frame = Path(variant["frame"])
            self.assertFalse(frame.is_absolute())
            self.assertTrue((original/frame).is_file())
        source["title"] = "Revised"
        path.write_text(json.dumps(source), encoding="utf-8")
        self.invoke(revised, "--source", path)
        self.check_images(revised)
        replay = json.loads((revised/"source.json").read_bytes())
        self.assertEqual(replay["title"], "Revised")
        self.assertEqual([v["at"] for v in replay["variants"]], [0.4] * 3)
        self.assertNotEqual((original/"cover-bold.png").read_bytes(),
                            (revised/"cover-bold.png").read_bytes())
        # A supplied recipe must never load a frame from another folder.
        source["variants"][0]["frame"] = "../second/" + source["variants"][0]["frame"]
        path.write_text(json.dumps(source), encoding="utf-8")
        self.invoke(self.root/"escaped", "--source", path, fail=True)
        self.assertFalse((self.root/"escaped").exists())

    def test_out_of_range(self):
        for at in ("-0.1", "3.0"):
            with self.subTest(at=at):
                out = self.root/f"invalid-{at}"
                self.invoke(out, *self.options, "--at", at, fail=True)
                self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
