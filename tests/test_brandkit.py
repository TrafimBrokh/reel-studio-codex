"""Palette, logo positioning and relative path checks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from brandkit import apply, read
from project import validate


class BrandKit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        Image.new("RGBA", (256, 64), "#012345").save(self.root / "my mark.png")
        project = {"version":2, "name":"Test", "clips":[
            dict(id="intro", kind="image", path="my mark.png", track=0, at=0, duration=2),
            dict(id="heading", kind="text", text="Hello", track=1, at=0, duration=1),
            dict(id="subtitle", kind="text", text="Caption", track=2, at=0, duration=1, caption=True),
            dict(id="cta", kind="text", text="Join", track=31, at=2, duration=1)]}
        (self.root/"edit.json").write_text(json.dumps(project))

    def cli(self, *args, succeeds=True):
        result = subprocess.run([sys.executable, "-B", str(S/"brandkit.py"), *args],
                                text=True, capture_output=True, cwd=self.root)
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return result.stdout

    def test_create_and_apply_profile(self):
        self.cli("new", "--logo", "my mark.png", "--corner", "bottom-left", "--accent",
                 "#F5901A", "-o", "brand/identity.json")
        kit = read(self.root/"brand/identity.json")
        self.assertEqual(kit["logo"]["path"], "../my mark.png")
        self.cli("apply", "edit.json", "brand/identity.json", "--accent-id", "cta", "-o", "next/v2.json")
        project = read(self.root/"next/v2.json")
        data = validate(project, self.root/"next")
        self.assertEqual(data["background"], kit["background"])
        self.assertEqual([c["color"] for c in data["clips"][1:4]],
                         [kit["title"], kit["caption"], "#F5901A"])
        mark = data["clips"][-1]
        self.assertEqual((mark["path"], mark["track"], mark["duration"]),
                         (str(self.root/"my mark.png"), 31, 3))
        self.assertAlmostEqual(mark["x"], .08 + .15 / 2)
        self.assertAlmostEqual(mark["y"], 1 - .08 - 1080/1920 * .15 / 8)
        updated = apply(project, self.root/"next", kit, self.root/"brand", self.root)
        self.assertEqual(len(updated["clips"]), 5)
        self.assertEqual(updated["clips"][0]["path"], "my mark.png")

    def test_guardrails_and_builtin(self):
        self.cli("new", "--title", "red", "-o", "invalid.json", succeeds=False)
        self.cli("new", "--logo", "my mark.png", "--opacity", "1.1", "-o", "invalid.json",
                 succeeds=False)
        self.cli("apply", "edit.json", "mono", "--accent-id", "intro", "-o", "invalid.json",
                 succeeds=False)
        self.assertFalse((self.root/"invalid.json").exists())
        self.cli("apply", "edit.json", "mono", "-o", "edited.json")
        self.cli("apply", "edit.json", "mono", "-o", "edited.json", succeeds=False)
        palette = json.loads(self.cli("list"))["mono"]
        self.assertEqual(read(self.root/"edited.json")["background"], palette["background"])
