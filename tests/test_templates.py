"""Offline checks for editable project templates."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import templates
from project import validate


class Templates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.still = self.root / "sample frame.png"
        Image.new("RGB", (72, 128), "#44BB77").save(self.still)

    def cli(self, *args, succeeds=True):
        result = subprocess.run([sys.executable, "-B", str(S/"templates.py"), *args],
                                text=True, capture_output=True, cwd=self.root)
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return result.stdout

    def test_fill_builtins_and_retime(self):
        clip = self.root / "short.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=72x128:d=2:r=30",
                        "-c:v", "libx264", str(clip)], check=True)
        for name in ("interview", "travel", "product"):
            self.assertIn(name, self.cli("list"))
            slots = json.loads(self.cli("show", name))
            args = []
            for slot, info in slots.items():
                value = {"video":clip.name, "visual":self.still.name, "text":"Путь = цель"}[info["kind"]]
                args.extend(["--set", f"{slot}={value}"])
            out = self.root / "edits" / f"{name}.json"
            if name == "interview":
                self.cli("create", name, *args, "-o", out, succeeds=False)
                self.assertFalse(out.exists())
            self.cli("create", name, *args, "-o", out, "--fit")
            data = validate(templates.load(out), out.parent)
            self.assertEqual((data["width"], data["height"]), (1080, 1920))
            duration = max(c["at"] + c["duration"] for c in data["clips"])
            self.assertAlmostEqual(duration, 2 if name == "interview" else 8)
            self.assertTrue(any(c.get("text") == "Путь = цель" for c in data["clips"]))

    def test_reuse_custom_and_preserve_relative_paths(self):
        original = {"version":2, "name":"New", "clips":[
            dict(id="shot", kind="image", path=self.still.name, at=0, track=0, duration=2),
            dict(id="repeat", kind="image", path=self.still.name, at=2, track=0, duration=2),
            dict(id="tag", kind="text", text="Initial", at=0, track=1, duration=1,
                 keyframes=[{"t":1,"scale":1.1}])]}
        templates.write(self.root/"edit.json", original)
        args = ["save", "edit.json", "--slot", "frame=shot", "--slot", "title=tag",
                "-o", "designs/series.json"]
        self.cli(*args)
        self.cli(*args, succeeds=False)
        self.assertIn("designs/series.json", self.cli("list", "--library", "designs"))
        design = self.root / "designs/series.json"
        self.assertNotIn(self.still.name, design.read_text())
        self.cli("create", design, "--set", "frame="+self.still.name, "-o", "new/next.json")
        result = templates.load(self.root/"new/next.json")
        self.assertEqual([c["path"] for c in result["clips"][:2]], ["../sample frame.png"]*2)
        self.assertEqual(result["clips"][-1], original["clips"][-1])
        self.assertEqual(templates.load(self.root/"edit.json"), original)

    def test_reject_invalid_bindings(self):
        design = templates.load(templates.BUILTINS / "interview.json")
        for values in ({}, {"speaker":str(self.still), "detail":str(self.still)},
                       {"speaker":"ignored", "detail":"ignored", "unknown":"ignored"}):
            with self.assertRaises(ValueError):
                templates.fill(design, values, self.root)
        with self.assertRaises(ValueError):
            templates.fields(["name=test", "name=again"])
