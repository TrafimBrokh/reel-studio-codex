"""Exercise the adjustment layer cache and a full v2 timeline render."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import adjust
from timeline import render
from project import media_info, validate


class Layers(unittest.TestCase):
    def test_validate_recipe(self):
        p = {"fps":30, "clips":[{"at":0, "duration":2}]}
        g = {"above":2, "grade":{"preset":"amber"}}
        self.assertEqual(adjust.plans([g], p)[0]["duration"], 2)
        for bad in [{"above":32}, {"at":2}, {"duration":3}, {"opacity":-1}, {"grade":{"unknown":1}}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                adjust.plans([dict(g, **bad)], p)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_adjustment_range_opacity_and_refresh(self):
        with tempfile.TemporaryDirectory(prefix="reel layers ") as temp:
            root = Path(temp)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=red:s=96x64:r=30:d=1", "-f", "lavfi", "-i", "anullsrc=d=1",
                            "-c:v", "libx264", "-c:a", "aac", str(root/"clip.mp4")], check=True)
            Image.new("RGB", (96,64), "blue").save(root/"logo.png")
            project = dict(version=2, width=96, height=64, trackSettings={"1":{"hidden":True}}, clips=[
                dict(kind="video", id="grade-001", track=0, path="clip.mp4", at=0, duration=1),
                dict(kind="image", id="hidden", track=1, path="logo.png", at=0, duration=1,
                     keyframes=[{"t":.25, "opacity":1}]),
                dict(kind="image", id="logo", track=3, path="logo.png", at=0, duration=1,
                     scale=.35, x=.25)], customField="kept")
            src = root/"project.json"
            src.write_text(json.dumps(project))
            recipe = root/"layers.json"
            recipe.write_text(json.dumps([dict(above=2, at=.2, duration=.4, opacity=.5,
                                               grade={"saturation":0})]))
            adjusted = adjust.build(src, recipe, root/"sub"/"look")
            data = json.loads(adjusted.read_text())
            self.assertEqual(len(data["clips"]), 4)
            self.assertEqual(data["customField"], "kept")
            self.assertEqual(json.loads(src.read_text()), project)
            video = render(data, adjusted.parent, root/"out")
            self.assertTrue(media_info(video)["audio"])
            pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(video), "-an",
                                              "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            def sample(n, x):
                i = (n*96*64 + 32*96 + x)*3
                return tuple(pixels[i:i+3])
            self.assertGreater(sample(5, 76)[0], 235)
            self.assertGreater(sample(18, 76)[0], 235)
            for i in [6, 12, 17]:
                self.assertTrue(125 < sample(i, 76)[0] < 185, sample(i, 76))
                self.assertGreater(sample(i, 24)[2], 220, sample(i, 24))
            rebuilt = adjust.build(adjusted, adjusted.parent/"layers.json", root/"refresh")
            validated = validate(json.loads(rebuilt.read_text()), rebuilt.parent)
            self.assertEqual(len(validated["clips"]), 4)
            recipe.write_text("[]")
            clean = adjust.build(rebuilt, recipe, root/"clean")
            self.assertEqual(len(json.loads(clean.read_text())["clips"]), 3)
            with self.assertRaises(FileExistsError):
                adjust.build(src, recipe, root/"clean")


if __name__ == "__main__":
    unittest.main()
