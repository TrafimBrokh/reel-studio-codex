"""Check footage review sheets and search metadata using synthetic silent video."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import footage_labels as labels


class LabelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clip = self.root / "две сцены.mp4"
        self.sheet = self.root / "review.jpg"

    def generate(self, source):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", source,
                        "-c:v", "libx264", "-threads", "1", "-an", self.clip], check=True)

    def test_hard_cut_contact_sheet_and_no_overwrite(self):
        self.generate("color=red:s=160x240:d=1[r];color=blue:s=160x240:d=1[b];[r][b]concat=n=2")
        with patch.object(labels.scenes, "vision", side_effect=AssertionError):
            data = labels.describe(self.clip, vision=False, sheet=self.sheet)
        self.assertTrue({"vertical", "160x240", "silent", "red", "blue"} <= set(data["labels"]))
        self.assertEqual([(m["start"], m["end"]) for m in data["moments"]], [(0, 1), (1, 2)])
        self.assertIn("red", data["moments"][0]["label"])
        self.assertIn("blue", data["moments"][1]["label"])
        with Image.open(self.sheet) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertGreater(image.getpixel((image.width // 4, image.height // 2))[0], 220)
            self.assertGreater(image.getpixel((3 * image.width // 4, image.height // 2))[2], 220)
        self.assertFalse(self.sheet.stat().st_mode & 0o077)
        original = self.sheet.read_bytes()
        with self.assertRaises(ValueError):
            labels.describe(self.clip, vision=False, sheet=self.sheet)
        self.assertEqual(self.sheet.read_bytes(), original)
        self.assertEqual(set(self.root.iterdir()), {self.clip, self.sheet})

    def test_single_frame_and_bounded_vision_text(self):
        self.generate("color=white:s=128x128:d=0.04")
        row = dict(labels=["Smart\n  Phone", "smart phone", "A" * 170, "\x00"],
                   ocr="Фото\n  Тест\u202e " + "X" * 1200, vector="unused")
        with patch.object(labels.scenes, "vision", return_value=[row]):
            data = labels.describe(self.clip, vision=True, sheet=self.sheet)
        self.assertEqual(data["labels"].count("smart phone"), 1)
        self.assertIn("square", data["labels"])
        self.assertTrue(all(0 < len(s) <= 100 and s.isprintable() for s in data["labels"]))
        moment, = data["moments"]
        self.assertEqual((moment["start"], moment["end"]), (0, .04))
        self.assertTrue(moment["label"].isprintable())
        self.assertLessEqual(len(moment["label"]), 500)
        self.assertIn("Фото Тест", moment["label"])
        self.assertNotIn("unused", str(data))

    def test_frame_budget_spans_long_and_busy_clips(self):
        info = dict(width=320, height=180)
        with patch.object(labels.scenes, "cuts", return_value=range(1, 46)) as cuts:
            for duration in (46, 3600):
                windows = labels._windows(self.clip, dict(info, duration=duration))
                self.assertEqual(len(windows), labels.MAX_FRAMES)
                self.assertEqual((windows[0][0], windows[-1][1]), (0, duration))
                self.assertTrue(all(0 <= start < end <= duration for start, end in windows))
            cuts.assert_called_once()

    def test_sparse_video_does_not_label_empty_windows(self):
        self.generate("color=orange:s=256x144:r=1/10:d=25")
        data = labels.describe(self.clip, vision=False, sheet=self.sheet)
        self.assertEqual([(m["start"], m["end"]) for m in data["moments"]],
                         [(0, 3), (9, 12), (18, 21)])

    def test_no_partial_output_on_vision_failure(self):
        self.generate("color=black:s=128x96:d=0.2")
        with patch.object(labels.scenes, "vision", side_effect=ValueError("Vision unavailable")):
            with self.assertRaisesRegex(ValueError, "Vision"):
                labels.describe(self.clip, vision=True, sheet=self.sheet)
        self.assertEqual(list(self.root.iterdir()), [self.clip])
        self.sheet.symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            labels.describe(self.clip, vision=False, sheet=self.sheet)
        self.assertFalse((self.root / "missing").exists())


if __name__ == "__main__":
    unittest.main()
