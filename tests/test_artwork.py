import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"


class Artwork(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root/"old edit.json"
        Image.new("RGB", (90, 160), "teal").save(self.root/"original.png")
        self.project.write_text(json.dumps(dict(version=2, width=90, height=160, fps=25,
            custom="keep", clips=[dict(id="art-0", at=0, duration=3, track=1, kind="image",
                                       path="original.png", custom=1)])))

    def invoke(self, action, *options, fail=False):
        result = subprocess.run([sys.executable, "-B", str(S/"artwork.py"), action,
                                 self.project, *options], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, not fail, result.stderr)

    def test_brief_and_motion(self):
        self.invoke("brief", "--prompt", "Cold lake", "--zoom", "1.1", "--at", "0.29",
                    "--duration", "1", "-o", "brief")
        body = json.loads((self.root/"brief/imagegen.json").read_text())
        self.assertIn("9:16", body["prompt"])
        self.assertNotIn("original.png", str(body))
        self.invoke("apply", "brief", "original.png", "-o", "edit/new")
        doc = json.loads((self.root/"edit/new/project.json").read_text())
        self.assertEqual(doc["custom"], "keep")
        base, shot = doc["clips"]
        self.assertEqual(base["custom"], 1)
        self.assertEqual((self.root/"edit/new"/base["path"]).resolve(), self.root/"original.png")
        self.assertEqual((shot["track"], shot["at"], shot["id"]), (2, .28, "art-1"))
        self.assertEqual(shot["keyframes"][0]["scale"], 1.1)
        self.invoke("apply", "brief", "original.png", "-o", "edit/new", fail=True)

    def test_overlay(self):
        self.invoke("brief", "--prompt", "Lantern", "--overlay", "--scale", ".3", "-o", "brief")
        self.invoke("apply", "brief", "original.png", "-o", "new", fail=True)
        image = Image.new("RGBA", (90, 160))
        image.paste("red", (20, 20, 70, 140))
        image.save(self.root/"overlay.png")
        self.invoke("apply", "brief", "overlay.png", "-o", "new")
        self.assertEqual((self.root/"new/artwork.png").read_bytes(), (self.root/"overlay.png").read_bytes())
        self.assertEqual(len(json.loads(self.project.read_text())["clips"]), 1)
