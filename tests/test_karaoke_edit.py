"""Word-specific timing, visual accents and editable source metadata."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import karaoke
from project import validate


class EditableWords(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory(prefix="timed words ") as folder:
            root = Path(folder)
            scene = dict(version=2, width=320, height=240, fps=25, clips=[
                dict(kind="text", text="Other", caption=True, id="title", track=1, at=0, duration=2),
                dict(kind="image", path="test.png", id="shot", track=0, at=0, duration=2)])
            Image.new("RGB", (320, 240)).save(root/"test.png")
            words = [dict(start=.02, end=.2, text="Here", accent=True),
                     dict(start=.4, end=.8, text="now"),
                     dict(start=.8, end=1.2, text="yes", breakBefore=True)]
            out = root/"render 1"
            path = karaoke.compose(scene, root, words, out, dict(hold=False, pop=False, size=.14),
                                   preserve_text=True, track=4)
            self.assertEqual(scene["clips"][-1]["path"], "test.png")
            result = json.loads(path.read_text())
            self.assertEqual(result["karaokeEdit"]["words"], words)
            self.assertFalse(result["karaokeEdit"]["style"]["hold"])
            self.assertEqual(result["clips"][0], scene["clips"][0])
            generated = validate(result, out)["clips"][2:]
            self.assertEqual([c["at"] for c in generated], [.04, .2, .4, .8])
            self.assertEqual({c["track"] for c in generated}, {4})
            self.assertIn("Here now\n\n2\n", (out/"captions.srt").read_text())
            self.assertEqual(json.loads((out/"emphasis.json").read_text()), [
                dict(text="Here", start=.04, end=.2, method="manual")])
            for i, c in enumerate(generated):
                with Image.open(c["path"]) as img:
                    pixels = set(img.getdata())
                    self.assertEqual((255, 208, 92, 255) in pixels, i == 0)
                    self.assertEqual((123, 255, 204, 255) in pixels, i >= 2)
                    self.assertIsNotNone(img.getbbox())

    def test_bad_flags_and_same_frame(self):
        for flag in ("accent", "breakBefore"):
            with self.assertRaises(ValueError):
                karaoke.read_words([{"start": 0, "end": 1, "text": "test", flag: 1}])
        with self.assertRaises(ValueError):
            karaoke.style({"hold": "yes"})
        group, = karaoke.phrases([dict(text="now", start=0, end=.1),
                                  dict(text="yes", start=.01, end=.3, accent=True)], 30, 30, 4)
        self.assertTrue(group[0]["accent"])
        self.assertEqual(group[0]["text"], "now yes")
