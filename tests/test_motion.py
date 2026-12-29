"""Fast checks without installing or launching Remotion."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import motion


class Motion(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.srt = self.root / "captions.srt"
        self.srt.write_text("1\n00:00:02,100 --> 00:00:03,700\nПривет!\n", encoding="utf-8")
        self.script = {"items": [
            {"kind": "lower-third", "cue": 1, "detail": "Director"},
            {"kind": "list", "at": 1, "duration": 3, "rows": ["Focus", {"text": "Roll", "delay": 1.2}]},
            {"kind": "callout", "text": "Record", "at": 3, "duration": 2, "x": .72}]}

    def test_timing_and_srt(self):
        start, props = motion.prepare({"fps": 30}, self.script, self.srt)
        self.assertEqual((start, props["frames"]), (1, 120))
        lower, items, pin = props["items"]
        self.assertEqual((lower["from"], lower["frames"], lower["text"]), (33, 48, "Привет!"))
        self.assertEqual(items["rows"][1]["delay"], 36)
        self.assertEqual((pin["x"], pin["from"]), (.72, 60))

    def test_input_guards(self):
        for bad in [{"kind": "invalid"}, {"kind": "lower-third", "cue": 2},
                    {"kind": "callout", "text": "x", "at": -1},
                    {"kind": "list", "at": 0, "rows": [{"text": "x", "delay": 3}]},
                    {"kind": "lower-third", "at": 0, "text": "x", "accent": "url(example)"}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                motion.prepare({}, {"items": [bad]}, self.srt)

    def test_append_and_protect_source(self):
        source, script = self.root / "project.json", self.root / "cards.json"
        project = {"version": 2, "name": "Original", "clips": [
            {"kind": "text", "text": "Card", "id": "motion-0", "track": 4, "duration": 6, "at": 0}]}
        source.write_text(json.dumps(project))
        script.write_text(json.dumps(self.script))
        target = self.root / "new edit"
        with patch.object(motion, "render", side_effect=lambda _, p, test: p.touch()):
            motion.build(source, script, target, self.srt)
            with self.assertRaises(FileExistsError):
                motion.build(source, script, target, self.srt)
        final = json.loads((target / "project.json").read_text())
        self.assertEqual(json.loads(source.read_text()), project)
        self.assertEqual(final["clips"][0], project["clips"][0])
        layer = final["clips"][1]
        self.assertEqual((layer["track"], layer["at"], layer["duration"], layer["id"]),
                         (5, 1, 4, "motion-1"))
        self.assertEqual((target / "graphics.json").read_bytes(), script.read_bytes())


if __name__ == "__main__":
    unittest.main()
