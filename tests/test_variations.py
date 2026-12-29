import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from project import validate
from variations import build


class Variations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root / "Source edit.json"
        self.out = self.root / "alternate edits"
        Image.new("RGB", (64, 64), "blue").save(self.root / "sample frame.png")
        self.base = dict(version=2, custom="retained", clips=[
            dict(id="hook-1", kind="image", path="sample frame.png", track=0, at=0, duration=3),
            dict(id="label", kind="text", track=1, text="Labels", at=1, duration=.4)])
        self.src.write_text(json.dumps(self.base))

    def test_combinations_and_no_title_overlap(self):
        result = json.loads(subprocess.check_output([
            sys.executable, "-B", str(S/"variations.py"), str(self.src),
            "--hook", "One", "--hook", "Два", "--ending", "End", "--ending", "Done",
            "--out", str(self.out)]))
        self.assertEqual(len(result), 4)
        self.assertEqual(result, json.loads((self.out/"manifest.json").read_bytes()))
        for variant in result:
            data = json.loads((self.out/variant["project"]).read_bytes())
            validate(data, self.out)
            hook, ending = data["clips"][-2:]
            self.assertEqual(hook["duration"], 1.5)
            self.assertEqual(hook["duration"], ending["at"])
            self.assertEqual(data["custom"], "retained")
            self.assertFalse(Path(data["clips"][0]["path"]).is_absolute())
            self.assertEqual(variant["seconds"], 3)
        self.assertEqual(json.loads(self.src.read_bytes()), self.base)
        with self.assertRaises(FileExistsError):
            build(self.src, [{"name":"New"}], self.out)

    def test_inserts_and_replacements(self):
        manifest = build(self.src, [
            dict(name="Original"),
            dict(name="B", intro="sample frame.png", outro="sample frame.png",
                 replace={"label": "Try this"}),
            dict(name="C", remove=["label"])], self.out, seconds=.5)
        self.assertEqual([row["seconds"] for row in manifest], [3, 4, 3])
        b = json.loads((self.out/"02.json").read_bytes())
        validate(b, self.out)
        self.assertEqual([clip["at"] for clip in b["clips"]], [.5, 1.5, 0, 3.5])
        self.assertEqual(b["clips"][1]["text"], "Try this")
        self.assertEqual(len(json.loads((self.out/"03.json").read_bytes())["clips"]), 1)

    def test_bad_variation_is_atomic(self):
        for spec in (dict(name="B", replace={"absent": "Oops"}), dict(name="A"),
                     dict(name="B", remove=["invalid"]), dict(name="B", hokk="typo")):
            with self.assertRaises(ValueError):
                build(self.src, [dict(name="A"), spec], self.out)
            self.assertFalse(self.out.exists())
