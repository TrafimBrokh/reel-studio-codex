"""Focused local reference matching. No private inputs or network access."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import stylematch
import style_details
from animate import FONTS
from project import validate


class ReferenceMoment(unittest.TestCase):
    def test_matched_face_and_editable_copy(self):
        path = next((Path(p) for p in FONTS if Path(p).is_file()), None)
        if not path:
            self.skipTest("Install Arial or DejaVu Sans")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            im = Image.new("RGB", (640, 360), "#808080")
            font = ImageFont.truetype(str(path), 50)
            family = font.getname()[0]
            pen = ImageDraw.Draw(im)
            words = "HEADING"
            pen.text((324, 227), words, font=font, anchor="mm", fill="#111111",
                     stroke_width=3, stroke_fill="#111111")
            pen.text((320, 220), words, font=font, anchor="mm", fill="white",
                     stroke_width=3, stroke_fill="#111111")
            im.save(root/"heading.png")
            box = [.5, 220/360, 48/360, 320/640]
            with patch("style_details.installed", return_value={(family, True): path}):
                detail = style_details.typography(root/"heading.png", box, words)
            self.assertNotIn(words, json.dumps(detail))
            self.assertEqual(detail["titleStyle"]["family"], family)
            self.assertTrue(detail["titleStyle"]["bold"])
            self.assertGreater(detail["titleStyle"]["outline"], 0)
            self.assertGreater(detail["titleStyle"]["shadow"], 0)
            raw = dict(version=2, fps=25, clips=[
                dict(kind="text", text="New", at=0, duration=3, id="a", track=1),
                dict(kind="text", text="Same", at=3, duration=2, id="b", track=1)])
            result, ids = stylematch.transfer(raw, detail, "text", ["a"])
            self.assertEqual(ids, ["a"])
            self.assertEqual(raw["clips"][1], result["clips"][1])
            self.assertNotIn("titleStyle", raw["clips"][0])
            first = validate(result, root)["clips"][0]
            self.assertEqual((first["text"], first["duration"]), ("New", 3))
            self.assertAlmostEqual(first["y"], 220/360, delta=.02)
            self.assertEqual(first["color"], "#FFFFFF")

    def test_optical_change(self):
        def read(curve):
            return style_details.transition([Image.new("RGB", (16, 16), (n,)*3) for n in curve])

        self.assertIsNone(read([120]*8))
        self.assertEqual(read([120, 80, 40, 0, 40, 80, 120])["kind"], "dip")
        self.assertEqual(read([100, 100, 255, 100, 100])["kind"], "flash")
        self.assertEqual(read([140]*4+[50]*5)["kind"], "cut")
        self.assertEqual(read([50, 70, 90, 110, 130, 150])["kind"], "dissolve")

    def test_transition_keeps_audio_and_timeline(self):
        clips = [dict(kind="video", id=str(i), at=i, duration=1, track=0,
                      volume=.75, offset=1, path=f"{i}.mov") for i in range(2)]
        project = dict(fps=25, clips=clips, custom=["keep"])
        for kind in ("dip", "flash", "dissolve"):
            detail = dict(transition=dict(kind=kind, seconds=.4))
            edit, ids = stylematch.transfer(project, detail, "transition", ["1"])
            self.assertEqual(ids, ["1"])
            self.assertEqual(edit["custom"], ["keep"])
            self.assertEqual([c["volume"] for c in edit["clips"][:2]], [.75, .75])
            self.assertEqual(max(c["at"]+c["duration"] for c in edit["clips"]), 2)
            if kind == "dissolve":
                self.assertEqual(edit["clips"][-1]["volume"], 0)
                self.assertAlmostEqual(edit["clips"][-1]["at"], .6)
            else:
                self.assertEqual(edit["clips"][1]["keyframes"][1]["t"], .2)
        self.assertNotIn("keyframes", clips[0])
        with self.assertRaises(ValueError):
            stylematch.transfer(project, {}, "transition")

    def test_cli_scale_range_then_transfer_to_project(self):
        with tempfile.TemporaryDirectory(prefix="match ") as folder:
            root = Path(folder)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=red:s=128x128:r=24:d=1[r];color=blue:s=128x128:r=24:d=1[b];"
                            "[r][b]concat=n=2:v=1:a=0", "-threads", "1", "ref.mp4"],
                           cwd=root, check=True)
            Image.new("RGB", (128, 128), "gray").save(root/"mine.png")
            cmd = [sys.executable, "-B", str(S/"stylematch.py"), "ref.mp4"]
            args = ["mine.png", "--range", "0.5:1.5", "--duration", "3", "--fps", "24", "--out", "my edit"]
            subprocess.run(cmd+args, cwd=root, check=True, stdout=subprocess.DEVNULL)
            data = json.loads((root/"my edit/style.json").read_text())
            self.assertEqual(data["frames"], 72)
            self.assertEqual([s["frames"] for s in data["shots"]], [36, 36])
            self.assertEqual(data["samples"][0]["at"], 1)
            args = ["--project", "my edit/project.json", "--at", "1", "--only", "transition",
                    "--clip", "match-1", "--out", "another/edit"]
            subprocess.run(cmd+args, cwd=root, check=True, stdout=subprocess.DEVNULL)
            result = root/"another/edit"
            edit = validate(json.loads((result/"project.json").read_text()), result)
            self.assertEqual(edit["fps"], 24)
            self.assertEqual(edit["clips"][1]["duration"], 1.5)
            self.assertEqual(json.loads((result/"style.json").read_text())["style"]["transition"]["kind"], "cut")
            self.assertEqual(Path(edit["clips"][0]["path"]), (root/"mine.png").resolve())
            self.assertNotIn("ref.mp4", (result/"project.json").read_text())

    def test_invalid_times(self):
        for at, span in ((3, None), (float("nan"), None), (None, (1, 1)),
                         (None, (-1, 1)), (None, (2, 4)), (.5, (.2, .8))):
            with self.assertRaises(ValueError):
                stylematch.marker(3, at, span)


if __name__ == "__main__":
    unittest.main()
