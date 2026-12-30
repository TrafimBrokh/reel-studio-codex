"""Offline handoffs from a timed draft to a private, reviewed delivery."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import cover_select
import producer
import project


class ProducerPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="producer inputs ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.video = cls.root/"field.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=3",
                        "-f", "lavfi", "-i", "sine=frequency=300:duration=3",
                        "-c:v", "libx264", "-threads", "1", "-c:a", "aac", cls.video], check=True)
        cls.words = cls.root/"words.json"
        tokens = [dict(word=t, start=i/2, end=(i+1)/2) for i, t in
                  enumerate("Look at the clouds above us.".split())]
        cls.words.write_text(json.dumps(dict(word_segments=tokens)))

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.draft = self.work/"first pass"
        self.out = self.work/"delivery"
        self.flags = [str(self.video), "--brief", "vertical", "--basic", "--size", "180x320"]
        self.edit = ["--talking-head", "--intimate", "--words", str(self.words)]
        self.report = dict(quality=dict(duration=3, issues=[], summary=dict(errors=0, warnings=0)),
                           faces=None, director=dict(recommendations=[]), frames=dict(hasAudio=True),
                           warnings=[], gemini=None, repair=None)

    @staticmethod
    def render(raw, root, folder):
        project.validate(raw, root)
        folder.mkdir()
        (folder/"export.mp4").write_bytes(b"synthetic test render")
        (folder/"build.md").write_text("Render log")
        return folder/"export.mp4"

    def prepare(self, *args):
        return producer.cli(["draft", *self.flags, *self.edit, *args, "-o", str(self.draft)])

    def deliver(self, pending, *args):
        return producer.cli(["finish", str(self.draft), "--approved-cut", pending["cut"],
                             "-o", str(self.out), *args])

    def test_captioned_copy_keeps_approval_on_story_and_reports_on_layers(self):
        with patch("timeline.render", side_effect=self.render) as renderer:
            pending = self.prepare("--short-captions", "--hook", "Clouds")
            proposal = Path(pending["assembly"])
            self.assertEqual(proposal, self.draft/"captions/project.json")
            layers = json.loads(proposal.read_bytes())["clips"]
            self.assertEqual({c["track"] for c in layers if c.get("karaoke")}, {4})
            self.assertFalse(any(c.get("caption") for c in layers))
            self.assertEqual([c["text"] for c in layers if c["id"] == "short-hook"], ["Clouds"])
            self.assertEqual([c["track"] for c in renderer.call_args.args[0]["clips"]], [0])
            self.assertEqual(json.loads((self.draft/"decision.json").read_bytes())["style"], "intimate")
            check = dict(status="review", style="intimate")
            with patch("film_review.review", return_value=self.report), \
                    patch("talking_check.analyze", return_value=check) as vision:
                result = self.deliver(pending, "--talking-check")
            vision.assert_called_once_with(self.out/"export/export.mp4", "intimate")
            self.assertEqual(json.loads(Path(result["talkingCheck"]).read_bytes()), check)
            self.assertEqual(result["checks"]["talkingCheck"], "review")
            delivered = json.loads(Path(result["project"]).read_bytes())
            self.assertEqual([c["id"] for c in layers], [c["id"] for c in delivered["clips"]])
            for c in delivered["clips"]:
                if c.get("karaoke"):
                    self.assertTrue((self.out/c["path"]).resolve().is_file())
            self.assertEqual(result["status"], "needs_review")
            self.assertEqual(result["verdict"], "incomplete")
            self.assertEqual(json.loads(Path(result["verdictFile"]).read_bytes())["cut"], pending["cut"])
            book = Path(result["book"]).read_text()
            for item in ("Edited word timings", "verdict.md", "talking-check.json", "short-hook"):
                self.assertIn(item, book)
            self.assertEqual(Path(result["build"]).read_text(), "Render log")

    def test_no_faces_and_untrusted_sidecars(self):
        with patch("timeline.render", side_effect=self.render), \
                patch("film_review.review", return_value=self.report) as review, \
                patch("talking_check.analyze") as vision:
            pending = self.prepare()
            (self.draft/"assembly/words.json").write_text("not the signed words")
            result = self.deliver(pending, "--talking-check", "rapid", "--no-faces")
            self.assertFalse(review.call_args.kwargs["faces"])
            self.assertFalse(review.call_args.kwargs["gemini"])
            vision.assert_not_called()
            self.assertFalse((self.out/"talking-check.json").exists())
            self.assertNotIn("Edited word timings", Path(result["book"]).read_text())
            self.assertIn("words.json", str(result["warnings"]))

    def test_recording_options_require_the_right_draft(self):
        for option in (["--talking-head"], ["--words", str(self.words)], ["--rapid-opening"],
                       ["--intimate"], ["--short-captions"], ["--hook", "Hi"], ["--trim-fillers"]):
            with self.subTest(option=option), self.assertRaisesRegex(ValueError, "recordings"):
                producer.cli(["draft", "--project", "ignored.json", *option, "-o", str(self.draft)])
        for option in (["--hook", "Hi"], ["--short-captions"], ["--talking-head", "--no-speech"]):
            with self.subTest(option=option), self.assertRaises(ValueError):
                producer.cli(["draft", *self.flags, *option, "-o", str(self.draft)])
        self.assertFalse(self.draft.exists())

    def test_private_kit_and_selected_image_only(self):
        selected, kit = self.work/"chosen", self.work/"posts"
        Image.new("RGB", (1080, 1920), "#405060").save(self.work/"cover-minimal.png")
        cover = dict(style="minimal", at=.2, title="Clouds", file="cover-minimal.png")
        report = self.work/"covers.json"
        report.write_text(json.dumps(dict(variants=[cover])))
        cover_select.select(report, "minimal", selected)
        script = self.work/"script.txt"
        script.write_text("Look at the clouds above us.")
        subprocess.run([sys.executable, "-B", S/"publish_kit.py", "--script", script,
                        "--cover", selected, "--out", kit], capture_output=True, check=True)
        (selected/"extra").write_text("private")
        (kit/"extra").write_text("private")
        with patch("timeline.render", side_effect=self.render), patch("film_review.review", return_value=self.report):
            pending = self.prepare()
            result = self.deliver(pending, "--cover", str(selected), "--kit", str(kit))
        self.assertEqual(Path(result["cover"]).read_bytes(), (selected/"cover.png").read_bytes())
        self.assertIs(json.loads(Path(result["kit"]).read_bytes())["published"], False)
        self.assertFalse((self.out/"cover/extra").exists())
        self.assertFalse((self.out/"kit/extra").exists())
        self.assertIn("kit/kit.md", Path(result["book"]).read_text())
        self.out = self.work/"inconsistent"
        (kit/"kit.md").write_text("Stale draft")
        with patch("timeline.render") as render, self.assertRaises(ValueError):
            self.deliver(pending, "--cover", str(selected), "--kit", str(kit))
        render.assert_not_called()
        self.assertFalse((self.out/"cover").exists())
        self.assertFalse((self.out/"kit").exists())

    def test_optional_sampling_failure_keeps_the_main_verdict(self):
        with patch("timeline.render", side_effect=self.render), \
                patch("film_review.review", return_value=self.report), \
                patch("talking_check.analyze", side_effect=ValueError("sampling failed")):
            pending = self.prepare()
            result = self.deliver(pending, "--talking-check", "rapid")
        self.assertEqual(result["checks"]["talkingCheck"], "unknown")
        self.assertTrue(Path(result["verdictFile"]).is_file())
        self.assertTrue(Path(result["book"]).is_file())


if __name__ == "__main__":
    unittest.main()
