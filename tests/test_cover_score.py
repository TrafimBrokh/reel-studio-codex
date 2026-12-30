"""Offline cover ranking with synthetic portrait frames and face observations."""
import math
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import cover_score


class CoverScoreTests(unittest.TestCase):
    def setUp(self):
        self.frame = Image.new("RGB", (216, 384), (65, 75, 96))
        draw = ImageDraw.Draw(self.frame)
        for y in range(0, self.frame.height, 24):
            for x in range(24 * ((y // 24) % 2), self.frame.width, 48):
                draw.rectangle((x, y, x + 23, y + 23), fill=(200, 176, 150))
        self.face = dict(box=[.3, .2, .4, .3], quality=.95, eyes=1.0)

    def checked_score(self, image, **kwargs):
        result = cover_score.score(image, **kwargs)
        self.assertIsInstance(result, dict)
        for key in ("score", "sharpness", "exposure", "contrast"):
            self.assertIn(type(result[key]), (int, float))
            self.assertTrue(math.isfinite(result[key]), key)
        self.assertGreaterEqual(result["score"], 0)
        self.assertLessEqual(result["score"], 100)
        return result

    def test_prefers_sharp_frame_to_blurred_copy(self):
        sharp = self.checked_score(self.frame)
        blurred = self.checked_score(self.frame.filter(ImageFilter.GaussianBlur(radius=5)))
        self.assertGreater(sharp["sharpness"], blurred["sharpness"])
        self.assertGreater(sharp["score"], blurred["score"])

    def test_prefers_detail_to_blank_frames(self):
        sharp = self.checked_score(self.frame)
        for level in (0, 128, 255):
            with self.subTest(level=level):
                blank = self.checked_score(Image.new("RGB", self.frame.size, (level,) * 3))
                self.assertGreater(sharp["contrast"], blank["contrast"])
                self.assertGreater(sharp["score"], blank["score"])
                if level in (0, 255):
                    self.assertGreater(sharp["exposure"], blank["exposure"])

    def test_prefers_focus_inside_the_face_box(self):
        # Identical global detail, with only the upper half in focus.
        blurred = self.frame.filter(ImageFilter.GaussianBlur(radius=5))
        self.frame.paste(blurred.crop((0, 192, 216, 384)), (0, 192))
        upper = self.checked_score(self.frame, face=self.face)
        lower = self.checked_score(self.frame, face=dict(self.face, box=[.3, .7, .4, .3]))
        self.assertGreater(upper["score"], lower["score"])

    def test_prefers_open_eyes_at_equal_face_quality(self):
        awake = self.checked_score(self.frame, face=self.face)
        blink = self.checked_score(self.frame, face=dict(self.face, eyes=0.0))
        self.assertGreater(awake["score"], blink["score"])

    def test_missing_face_measurements(self):
        for quality, eyes in ((None, None), (None, 1.0), (.95, None)):
            with self.subTest(quality=quality, eyes=eyes):
                self.checked_score(self.frame, face=dict(self.face, quality=quality, eyes=eyes))


if __name__ == "__main__":
    unittest.main()
