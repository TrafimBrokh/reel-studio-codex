"""Offline checks for automatic scene descriptions and their search fields."""
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import describe
import scenes
import semantic


class Descriptions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_motion_needs_consistent_displacement(self):
        pixels = random.Random(12).randbytes(48*36)
        frame = Image.frombytes("L", (48, 36), pixels)
        paths = []
        for i in range(3):
            paths.append(self.root/f"shift {i}.png")
            ImageChops.offset(frame, i*3, 0).save(paths[-1])
        self.assertIn("move right", describe.motion(paths).text)
        self.assertIn("move left", describe.motion(paths[::-1]).text)
        self.assertNotIn("move right", describe.motion([*paths[:2], paths[0]]).text)

    def test_consensus_and_abstention(self):
        def scores(phrase, strength):
            return [strength if key == phrase else .15 for key in describe.ACTIONS + describe.SUBJECTS]

        phrase = "someone typing on a keyboard"
        strong = scores(phrase, .32)
        weak = scores(phrase, .23)
        ambiguous = list(strong)
        ambiguous[0] = .319
        self.assertFalse(describe.choose([strong, weak, ambiguous]))
        result = describe.choose([strong, weak, strong])
        self.assertEqual(result, phrase)
        note = describe.compose({"labels": ["computer"], "ocr": "private text"}, "Still.", result)
        self.assertIn(phrase, note)
        self.assertIn("Text appears", note)
        self.assertNotIn("private text", note)
        self.assertTrue(scenes.rank([dict(labels=[note], speech="", ocr="")], "печатает", "visual"))
        self.assertIn("test pattern", describe.compose({"labels": ["document"]}, "Still.",
                                                       "a test pattern with color bars"))

    def test_multi_frame_vision_and_search(self):
        paths = []
        for i in range(3):
            path = self.root/f"{i}.jpg"
            frame = Image.new("RGB", (48, 36), ("red", "green", "blue")[i])
            frame.paste("white", (0, 0, 15, 20))
            frame.save(path)
            paths.append(path)

        def vision(inputs):
            self.assertEqual(inputs, [paths[1], paths[0], paths[2]])
            return [{"labels": [name], "ocr": ""} for name in ("face", "car", "bicycle")]

        scene = {}
        rows = describe.annotate([scene], [paths], vision, "basic", [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["labels"], ["face"])
        self.assertIn("from a car to a bicycle", scene["description"])
        self.assertIn("from red to blue", scene["description"])
        self.assertEqual(describe.subject(["outdoor", "running"]), "someone running")
        self.assertFalse(scenes.rank([dict(labels=[], speech="", ocr="")], "car", "description"))

    def test_missing_clip_does_not_download(self):
        warnings = []
        with patch.object(semantic, "MODEL", self.root/"absent"), patch("subprocess.run") as worker:
            self.assertEqual(describe.predictions([["frame"]], "auto", warnings), [""])
            worker.assert_not_called()
            self.assertIn("basic", warnings[0])
            worker.side_effect = OSError("no worker")
            with self.assertRaisesRegex(ValueError, "Local CLIP required"):
                describe.predictions([["frame"]], "clip", [])

    def test_index_search_cut_and_opt_out(self):
        source = self.root/"tiny clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=128x72:d=1",
                        "-f", "lavfi", "-i", "color=blue:s=128x72:d=1", "-filter_complex",
                        "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-c:v", "libx264",
                        str(source)], check=True)

        def cli(*args):
            return subprocess.run([sys.executable, "-B", str(SCRIPTS/"scenes.py"), *args],
                                  capture_output=True, check=True, text=True).stdout

        folder = self.root/"scene index"
        cli("index", source, "--no-vision", "--describe", "basic", "--out", folder)
        data = json.loads((folder/"index.json").read_text())
        self.assertEqual(len(data["scenes"]), 2)
        self.assertEqual(len(list(folder.rglob("*.jpg"))), 2)
        for field in ("description", "visual", "all"):
            hits = json.loads(cli("search", folder, "blue still", "--field", field, "--json"))
            self.assertEqual([row["id"] for row in hits], ["s00002"])
            self.assertIn(hits[0]["description"], hits[0]["labels"])
        self.assertFalse(json.loads(cli("search", folder, "blue", "--field", "ocr", "--json")))
        plain = self.root/"legacy"
        cli("index", source, "--no-vision", "--describe", "off", "--out", plain)
        self.assertNotIn("description", json.loads((plain/"index.json").read_text())["scenes"][0])


if __name__ == "__main__":
    unittest.main()
