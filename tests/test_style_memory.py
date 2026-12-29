"""Cross-session learning, isolation, non-destructive styling and timing checks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from project import validate


class StyleMemory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        Image.new("RGB", (100, 100), "#FF8855").save(self.root / "private media.png")
        self.final = dict(version=2, fps=25, width=1000, height=1500, background="#ABCDEF",
                          trackSettings={"3": {"hidden": True}}, clips=[
            dict(id="photo", track=0, kind="image", path="private media.png",
                 at=0, duration=1.04, effect="warm", fit="contain"),
            dict(id="title", track=1, kind="text", text="private copy", at=0,
                 duration=.4, fontSize=100, color="#AA00AA"),
            dict(id="sub", track=2, kind="text", text="private line", caption=True,
                 at=.4, duration=.6, fontSize=60, y=.8, color="#00FF00"),
            dict(id="hidden", track=3, kind="text", text="scratch", at=0, duration=1)
        ])
        self.save("accepted.json", self.final)

    def save(self, name, project):
        (self.root / name).write_text(json.dumps(project), encoding="utf-8")

    def cli(self, action, *options, channel="A / Б", ok=True):
        result = subprocess.run([sys.executable, "-B", str(S / "style_memory.py"),
                                 "--library", "style data", action, "--channel", channel, *options],
                                text=True, capture_output=True, cwd=self.root)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        if ok:
            return json.loads(result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_persistence_history_and_reset(self):
        self.assertEqual(self.cli("inspect")["samples"], 0)
        self.cli("learn", "accepted.json", "accepted.json")
        self.assertEqual(self.cli("learn", "accepted.json")["samples"], 1)
        self.final["clips"][0].update(duration=3, effect="cool")
        self.final["clips"][1]["fontSize"] = 80
        self.save("other.json", self.final)
        style = self.cli("learn", "other.json")["style"]
        self.assertEqual(style["effect"], "cool")
        self.assertEqual(style["titleSize"], .09)
        self.assertEqual(style["shotSeconds"], 2.02)
        history = self.cli("history")["history"]
        self.assertEqual([x["style"]["effect"] for x in history], ["cool", "warm"])
        profile, = (self.root / "style data").glob("*.json")
        self.assertNotIn("private", profile.read_text())
        self.assertEqual(self.cli("inspect", channel="B")["samples"], 0)
        self.cli("learn", "other.json", channel="B")
        self.cli("reset", ok=False)
        self.assertEqual(self.cli("inspect")["samples"], 2)
        self.cli("reset", "--yes")
        self.assertEqual(self.cli("inspect")["samples"], 0)
        self.assertEqual(self.cli("inspect", channel="B")["samples"], 1)

    def test_new_copy_scales_text_and_keeps_paths(self):
        self.cli("learn", "accepted.json")
        draft = self.final
        draft.update(width=500, height=750, background="#000000", custom=True)
        for clip in draft["clips"]:
            clip.update(color="#FFFFFF", fontSize=20, y=.4, effect="none")
        draft["clips"].append(dict(draft["clips"][0], id="logo", track=4, brandOverlay=True))
        self.save("new draft.json", draft)
        target = self.root / "next version/project.json"
        self.cli("apply", "new draft.json", "-o", target)
        new = json.loads(target.read_text())
        self.assertEqual(validate(new, target.parent)["clips"][0]["path"], str(self.root / "private media.png"))
        self.assertEqual(new["background"], "#ABCDEF")
        photo, title, caption, hidden, logo = new["clips"]
        self.assertEqual((photo["effect"], photo["duration"]), ("warm", 1.04))
        self.assertEqual((title["color"], title["fontSize"], title["y"]), ("#AA00AA", 50, .4))
        self.assertEqual((caption["color"], caption["fontSize"], caption["y"]), ("#00FF00", 30, .8))
        self.assertEqual(hidden, draft["clips"][3])
        self.assertTrue(new["custom"] and logo["brandOverlay"])
        self.assertEqual(logo["effect"], "none")
        self.cli("apply", "new draft.json", "-o", target, ok=False)
        self.assertEqual(json.loads((self.root / "new draft.json").read_text()), draft)

    def test_pacing_on_target_frame_grid_only(self):
        self.cli("learn", "accepted.json")
        self.cli("apply", "accepted.json", "--pace", "-o", "unsafe.json", ok=False)
        self.assertFalse((self.root / "unsafe.json").exists())
        photo = self.final["clips"][0]
        self.save("sequence.json", dict(version=2, fps=60, clips=[
            dict(photo, duration=5), dict(photo, id="end", at=5, duration=.5)]))
        self.cli("apply", "sequence.json", "--pace", "-o", "copy.json")
        data = validate(json.loads((self.root / "copy.json").read_text()), self.root)
        first, second = data["clips"]
        self.assertEqual(first["duration"], 62 / 60)
        self.assertEqual(second["at"], first["duration"])
        self.assertEqual(second["duration"], .5)

    def test_invalid_batch_leaves_no_sample(self):
        self.save("bad.json", dict(version=2, clips=[]))
        self.cli("learn", "accepted.json", "bad.json", ok=False)
        self.assertEqual(self.cli("inspect")["samples"], 0)
        self.cli("apply", "accepted.json", "-o", "untrained.json", ok=False)
        self.assertFalse((self.root / "untrained.json").exists())


if __name__ == "__main__":
    unittest.main()
