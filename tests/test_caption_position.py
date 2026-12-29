"""Caption placement on a synthetic timeline. No external media or Vision required."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
from caption_position import placement, position
from project import validate


class CaptionPosition(unittest.TestCase):
    def test_multiple_faces_and_confidence(self):
        box = (.3, .7, .05)
        row = [[.1, .6, .35, .3, .9], [.45, .2, .15, .24, .8]]
        path, hits = placement([row, [], row], 0, 15, 5, box, .7)
        self.assertEqual(len(path), 1)
        self.assertEqual(hits, 0)
        self.assertLess(path[0][1] + .05, .6)
        self.assertEqual(placement([[[.1, .6, .5, .2, .1], [.8, .6, .1, .2, 1]]],
                                   0, 3, 5, box, .7), ([(0, .7)], 0))
        _, hits = placement([[[0, 0, 1, 1, 1]]], 1, 3, 5, box, .7)
        self.assertEqual(hits, 1)

    def test_proxy_and_frame_aligned_moves(self):
        with tempfile.TemporaryDirectory(prefix="captions here ") as tmp:
            root = Path(tmp)
            Image.new("RGB", (240, 320), "red").save(root/"frame.png")
            Image.new("RGBA", (240, 48), "blue").save(root/"words.png")
            background = dict(id="bg", kind="image", path="frame.png", at=0, duration=2, track=0)
            title = dict(id="native", kind="text", caption=True, at=0, duration=1, track=1,
                         text="Hello", y=.7, fontSize=20, keyframes=[dict(t=.2, opacity=.9)])
            words = dict(id="word", kind="image", karaoke=True, path="words.png", at=1,
                         duration=1, y=.7, track=1, fit="contain")
            project = root/"test.json"
            project.write_text(json.dumps(dict(version=2, fps=24, width=240, height=320,
                                               custom="preserved", clips=[background, title, words])))
            out = root/"relocated"/"new.json"
            top = [[.3, .0, .4, .58, .95]]
            bottom = [[.3, .4, .4, .6, .95]]
            with patch("caption_position.render_video") as render, patch(
                    "caption_position.analyze", return_value=[top]*3+[bottom]*9) as analyze:
                report = position(project, out)
            self.assertEqual(analyze.call_args.kwargs["stride"], 4)
            self.assertEqual(render.call_args.args[0]["clips"][1]["kind"], "audio")
            self.assertEqual(report["remainingOverlaps"], 0)
            data = json.loads(out.read_text())
            self.assertEqual(data["custom"], "preserved")
            self.assertEqual(data["clips"][1]["kind"], "text")
            original, native, plate = validate(data, out.parent)["clips"]
            self.assertEqual(Path(original["path"]), (root/"frame.png").resolve())
            self.assertLess(plate["y"], .4)
            points = native["keyframes"]
            self.assertEqual([round(k["t"]*24) for k in points if "y" in k], [0, 11, 12])
            self.assertEqual(points[1]["opacity"], .9)
            self.assertEqual(json.loads(project.read_text())["clips"][1], title)
            with self.assertRaises(ValueError):
                position(project, out)
