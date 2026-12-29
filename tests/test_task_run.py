"""Local project tasks use validated clips, frame-aligned cues and distinct outputs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import task_run


class ProjectTasks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="task tests ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        Image.new("RGB", (72, 72)).save(self.root/"blue card.png")
        self.project = dict(version=2, fps=25, clips=[
            dict(kind="text", id="title", text="Заголовок", at=0, duration=2, track=2),
            dict(kind="image", id="picture", path="blue card.png", at=.2, duration=1, track=0),
            dict(kind="text", id="first", caption=True, text="Это первая строка", at=.04, duration=.4, track=1),
            dict(kind="text", id="other", caption=True, text="Хм", at=.4, duration=.4, track=2),
            dict(kind="text", id="hidden", caption=True, text="SECRET", at=.4, duration=.4, track=3),
        ], trackSettings={"3": {"hidden": True}})
        self.file = self.root/"draft 1.json"
        self.file.write_text(json.dumps(self.project))

    def test_analysis(self):
        dest = self.root/"results"
        subprocess.run([sys.executable, "-B", str(SCRIPTS/"task_run.py"), "analysis",
                        str(self.file), "--out", str(dest)], check=True, capture_output=True)
        report = json.loads((dest/"report.json").read_text())
        self.assertEqual(report["frames"], 50)
        self.assertEqual(report["pictureGaps"], [[0, 5], [30, 50]])
        self.assertEqual(report["captions"], 2)
        self.assertEqual([x["issue"] for x in report["captionWarnings"]], ["fast", "overlap"])
        self.assertEqual(json.loads(self.file.read_text()), self.project)

    def test_captions(self):
        dest = self.root/"new folder"
        contents = task_run.run("captions", self.project, self.root, dest).read_text()
        self.assertIn("00:00:00,040 --> 00:00:00,440", contents)
        self.assertIn("Это первая строка", contents)
        self.assertNotIn("SECRET", contents)
        self.assertNotIn("Заголовок", contents)
        with self.assertRaises(FileExistsError):
            task_run.run("captions", self.project, self.root, dest)
        for kind in ("captions", "unknown"):
            with self.assertRaises(ValueError):
                task_run.run(kind, dict(self.project, clips=self.project["clips"][:1]), self.root, self.root/"none")
            self.assertFalse((self.root/"none").exists())

    def test_render_uses_timeline(self):
        with patch("timeline.render") as render:
            task_run.run("render", self.project, self.root, self.root/"out")
            render.assert_called_once_with(self.project, self.root, self.root/"out")


if __name__ == "__main__":
    unittest.main()
