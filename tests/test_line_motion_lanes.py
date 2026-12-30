"""Producer's named graphics lane remains usable beneath short captions."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import hyperframes


class ProducerLanes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "edit.json"
        self.out = self.root / "line"
        self.data = dict(version=2, fps=30, trackSettings={
            "1": {"name": "Cutaways"}, "2": {"name": "Titles"}, "3": {"name": "Graphics"}
        }, clips=[
            dict(id="picture", kind="text", text="Picture", at=0, duration=4, track=0),
            dict(id="caption", kind="text", text="Speech", caption=True, at=0, duration=4, track=4)
        ])

    def attach(self, data, at=1):
        validated = hyperframes.validate(data, self.root)
        return hyperframes.attach(self.project, deepcopy(data), validated, self.out, at, 1)

    def test_only_the_reserved_name_is_available(self):
        result = self.attach(self.data)
        self.assertEqual(result["clips"][-1]["track"], 3)
        self.assertEqual(result["trackSettings"], self.data["trackSettings"])
        for change in (dict(name="Titles"), dict(mute=True), dict(locked=True), dict(guard=True),
                       dict(hidden=True), dict(solo=True), dict(gain=.75), dict(group="Mix")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "dialogue captions"):
                data = deepcopy(self.data)
                data["trackSettings"]["3"].update(change)
                self.attach(data)
        for locked in ("3", 3):
            with self.subTest(locked=locked), self.assertRaisesRegex(ValueError, "dialogue captions"):
                self.attach(dict(self.data, lockedTracks=[locked]))

    def test_no_conflicts_with_title_or_existing_graphic(self):
        for track in (3, 4):
            with self.subTest(track=track), self.assertRaisesRegex(ValueError, "dialogue captions"):
                data = deepcopy(self.data)
                data["clips"].append(dict(id="title", kind="text", text="Title", track=track,
                                          at=0, duration=1.5))
                self.attach(data)
        # A title on the caption track ends at the boundary of the new graphic.
        self.assertEqual(self.attach(data, 1.5)["clips"][-1]["track"], 3)

    def test_trim_only_the_optional_hold_at_end_of_edit(self):
        Image.new("RGBA", (128, 128), (0, 0, 0, 0)).save(self.root / "words.png")
        self.data["clips"][1] = dict(id="short-word-1", kind="image", karaoke=True,
                                     path="words.png", at=2, duration=2, track=4)
        self.project.write_text(json.dumps(self.data))
        words = self.root / "transcript.json"
        args = [sys.executable, "-B", SCRIPTS / "line_motion.py", "--project", self.project,
                "--words", words, "--line", "final detail", "--width", "720", "--offline",
                "--out", self.out]
        for last, end in ((3.47, 4.05), (3.65, 3.95), (3.47, 3.95)):
            words.write_text(json.dumps([dict(word="final", start=2, end=2.9),
                                         dict(word="detail", start=last, end=end)]))
            run = subprocess.run(args, cwd=self.root, capture_output=True, text=True, timeout=45)
            if end > 4 or last > 3.5:
                self.assertNotEqual(run.returncode, 0)
                self.assertFalse(self.out.exists())
            else:
                self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(self.project.read_text()), self.data)
        result = json.loads((self.out / "project.json").read_text())
        insert = result["clips"][-1]
        self.assertEqual((insert["track"], insert["at"], insert["duration"]), (3, 2, 2))
        for name in ("line.json", "animation.json"):
            self.assertEqual(json.loads((self.out / name).read_text())["duration"], 2)
        hyperframes.verify(self.out / "insert.mp4", dict(width=720, fps=30, duration=2))


if __name__ == "__main__":
    unittest.main()
