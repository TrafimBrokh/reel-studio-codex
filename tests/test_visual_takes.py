"""Offline checks for take ranking using synthetic frames and simulated pose observations."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFilter

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import takes
from captions import write_srt
from project import validate


class VisualSelectionTests(unittest.TestCase):
    def test_blur_exposure_and_large_changes(self):
        image = Image.new("L", (384, 216), 90)
        draw = ImageDraw.Draw(image)
        for x in range(0, 384, 24):
            draw.rectangle((x, 10, x+12, 204), fill=160)
        clear = image.convert("RGB").tobytes()
        blur = image.filter(ImageFilter.GaussianBlur(radius=2)).convert("RGB").tobytes()
        black = bytes(len(clear))
        white = bytes([255])*len(clear)

        def penalty(raw):
            m = takes.picture_metrics(raw, *image.size)
            return takes.visual_penalty(m, False, True, False)

        self.assertLess(penalty(clear*2), penalty(blur*2))
        self.assertLess(penalty(blur*2), penalty(white*2))
        self.assertGreater(penalty(white+black), penalty(white*2))

    def test_pose_only_with_comparable_observations(self):
        front = [[.5, .5, .2, .3, -5]]
        side = [[.5, .5, .2, .3, -40, 0]]
        down = [[.7, .5, .2, .3, 5, 35]]
        def observation(rows):
            return dict(samples=len(rows), sharpness=16, frameChange=.03, meanLuma=120,
                        shadowFraction=0, highlightFraction=0, **takes.pose_metrics(rows))

        def compare(rows):
            group = [dict(metrics={}), dict(metrics={})]
            with patch.object(takes, "pose_worker", return_value="fake"), \
                 patch.object(takes, "inspect_take", side_effect=[
                     observation([front]*3), observation(rows)]):
                takes.rank_visual([group], "auto")
            return [c["metrics"]["visual"] for c in group]

        forward, turned = compare([side, down, side])
        self.assertEqual(turned["status"], "pose")
        self.assertEqual(turned["frontFraction"], 0)
        self.assertGreater(turned["headMotion"], 0)
        self.assertLess(forward["penalty"], turned["penalty"])
        for missing in [[[], side, []], [[], [], []]]:
            good, partial = compare(missing)
            self.assertEqual(good["status"], "frames")
            self.assertEqual(good["penalty"], partial["penalty"])

    def test_decode_failure_neutralizes_entire_group(self):
        group = [dict(metrics={}), dict(metrics={})]
        with patch.object(takes, "inspect_take", side_effect=[{}, ValueError("short read")]):
            takes.rank_visual([group], "frames")
        for candidate in group:
            self.assertEqual(candidate["metrics"]["visual"], dict(status="incomplete", penalty=0))

    def test_rank_in_speech_span_and_disable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            video = root/"two takes.mkv"
            script = video.with_suffix(".srt")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=black:s=320x180:r=30:d=1[a];testsrc2=s=320x180:r=30:d=1[b];"
                            "[a][b]concat=n=2:v=1:a=0", "-f", "lavfi", "-i",
                            "anullsrc=r=16000:cl=mono:d=2", "-c:v", "ffv1", "-c:a", "pcm_s16le",
                            video], check=True)
            write_srt([(0, 30, "Once again."), (30, 60, "Once again.")], script)
            for mode in ("frames", "off"):
                out = root/"new edit"/(mode+".json")
                subprocess.run([sys.executable, "-B", S/"takes.py", video, script,
                                "--visual", mode, "--captions", "-o", out],
                               check=True, capture_output=True)
                project = json.loads(out.read_text())
                validate(project, out.parent)
                a, b = project["takeReview"][0]["candidates"]
                self.assertEqual(project["clips"][0]["offset"], int(mode == "frames"))
                self.assertEqual(project["clips"][1]["at"], 0)
                if mode == "frames":
                    self.assertTrue(b["selected"])
                    self.assertEqual(a["voiceDb"], b["voiceDb"])
                    self.assertEqual(a["visual"]["samples"], 4)
                    self.assertGreater(a["visual"]["shadowFraction"], .99)
                    self.assertGreater(b["visual"]["sharpness"], a["visual"]["sharpness"])
                    self.assertGreater(b["score"], a["score"])
                else:
                    self.assertTrue(a["selected"])
                    self.assertNotIn("visual", a)
                    self.assertEqual(b["score"], a["score"])
