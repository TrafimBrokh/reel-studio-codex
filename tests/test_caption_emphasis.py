"""Offline keyword choice, exact frame spans and glyph animation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
from caption_emphasis import accents, poses, vocabulary
from karaoke import build, style
from project import validate


class CaptionEmphasis(unittest.TestCase):
    def test_choice(self):
        def choose(text, **settings):
            words = [dict(text=t, start=i*8, end=i*8+7) for i,t in enumerate(text.split())]
            return accents(words, style(settings), vocabulary(words), 24)

        self.assertEqual(choose("и вот это мы", emphasis=True), {})
        self.assertEqual(choose("Save up to 45%!", emphasis=True), {3: "auto"})
        self.assertEqual(choose("We use AI.", emphasis=True), {2: "auto"})
        self.assertEqual(choose("Это «Победа!»", keywords=["победа"]), {1: "keyword"})
        self.assertEqual(choose("SAVE 45%!", emphasis=True, keywords=["save"]), {0: "keyword"})
        self.assertEqual(choose("SAVE 45%!", keywords=["saving"]), {})
        for bad in (dict(emphasis=1), dict(keywords=["new phrase"]), dict(emphasis_size=2),
                    dict(emphasis=True, emphasis_color="#ffffff")):
            with self.assertRaises(ValueError):
                style(bad)

    def test_short_beats(self):
        for fps in (24, 25, 30, 50, 60):
            for n in range(1, 25):
                times = list(poses(9, 9+n, fps, True))
                self.assertEqual([f for a,b,_ in times for f in range(a,b)], list(range(9, 9+n)))
                self.assertTrue(all(b>a for a,b,_ in times))
                self.assertLessEqual(len(times), 3)
                self.assertEqual(list(poses(9, 9+n, fps, False)), [(9, 9+n, 1)])

    def test_pop_pixels_and_stationary_neighbours(self):
        with tempfile.TemporaryDirectory(prefix="accent clips ") as tmp:
            root = Path(tmp)
            Image.new("RGB", (480, 640), "blue").save(root/"frame.png")
            clip = dict(id="bg", kind="image", path="frame.png", at=0, duration=2, track=0)
            project = root/"test.json"
            project.write_text(json.dumps(dict(version=2, fps=24, width=480, height=640, clips=[clip])))
            words = [dict(text=t, start=i*.5, end=i*.5+.4) for i,t in enumerate(("Save", "50%", "today"))]
            out = root/"new edit"
            result = build(project, words, out, dict(emphasis=True, emphasis_color="#FF0000"))
            plates = validate(json.loads(result.read_text()), out)["clips"][1:]
            self.assertEqual([round(c["at"]*24) for c in plates], [0, 12, 13, 14, 24])
            self.assertEqual([round(c["duration"]*24) for c in plates], [12, 1, 1, 10, 10])
            self.assertEqual(json.loads((out/"emphasis.json").read_text()),
                             [dict(text="50%", start=.5, end=1, method="auto")])
            areas, neighbours = [], []
            for clip in plates[1:4]:
                with Image.open(clip["path"]) as img:
                    self.assertTrue(img.getbbox()[1] > 0 and img.getbbox()[3] < img.height)
                    neighbours.append(img.crop((0, 0, 145, img.height)).tobytes())
                    areas.append(list(img.getdata()).count((255, 0, 0, 255)))
            self.assertTrue(0 < areas[0] < areas[2] < areas[1])
            self.assertEqual(len(set(neighbours)), 1)
            self.assertIn("Save 50% today", (out/"captions.srt").read_text())
