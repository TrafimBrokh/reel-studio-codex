"""Exercise format selection and upload consent through the offline film report."""
from contextlib import ExitStack, redirect_stdout
from html import escape
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import film_review
import gemini_format


FORMAT = "talking-head"


class FilmFormat(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.video = self.root / "example clip.mp4"
        self.video.touch()
        self.out = self.root / "new review"
        quality = dict(duration=2, width=96, height=160, samples=8, issues=[],
                       summary=dict(total=0, truncated=False))
        direction = dict(duration=2, summary={}, recommendations=[], segments=[])
        self.quality = stack.enter_context(patch("visual_qa.analyze", return_value=quality))
        stack.enter_context(patch("film_director.analyze", return_value=direction))
        self.frames = stack.enter_context(patch("producer_frames.create", return_value=dict(frames=[])))
        verdict = dict(model="offline", hasAudio=False, deleted=True, summary="Example", notes=[])
        self.send = stack.enter_context(patch("gemini_review.review", return_value=verdict))

    def assert_profile_saved(self, slug=FORMAT):
        report = json.loads((self.out / "review.json").read_text(encoding="utf-8"))
        page = (self.out / "review.html").read_text(encoding="utf-8")
        profile = gemini_format.checklist(slug)
        self.assertEqual(report["reviewProfile"], profile)
        self.assertIn(escape(slug), page)
        self.assertTrue(profile["checklist"])
        for item in profile["checklist"]:
            self.assertIn(escape(item), page)
        return report

    def test_cli_profile_is_local_without_upload_flag(self):
        argv = ["film_review.py", str(self.video), "-o", str(self.out), "--no-faces",
                "--review-format", "faceless"]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as stdout:
            film_review.main()
        self.assertFalse(json.loads(stdout.getvalue())["gemini"])
        self.send.assert_not_called()
        self.frames.assert_not_called()
        self.assertIsNone(self.assert_profile_saved("faceless")["gemini"])

    def test_explicit_upload_passes_format_once(self):
        result = film_review.review(self.video, self.out, faces=False, gemini=True,
                                    review_format=FORMAT)
        self.send.assert_called_once_with(self.video, allow_upload=True, review_format=FORMAT)
        self.assertEqual(result["gemini"], self.send.return_value)
        self.assertEqual(result, self.assert_profile_saved())

    def test_format_keeps_spoken_lines_separately_opt_in(self):
        script = self.root / "lines.txt"
        script.write_text("Private example", encoding="utf-8")
        options = dict(faces=False, gemini=True, script=script, review_format=FORMAT)
        with self.assertRaises(ValueError):
            film_review.review(self.video, self.out, **options)
        self.send.assert_not_called()
        with patch("gemini_review.load_script", return_value=["Private example"]):
            film_review.review(self.video, self.out, allow_script=True, **options)
        self.send.assert_called_once()
        sent = self.send.call_args.kwargs
        self.assertEqual(sent["review_format"], FORMAT)
        self.assertTrue(sent["allow_script"])
        self.assertFalse(sent["script"].exists())
        self.assertNotIn("Private example", json.dumps(self.assert_profile_saved()))

    def test_failed_upload_keeps_local_checklist(self):
        self.send.side_effect = ValueError("private service diagnostics")
        film_review.review(self.video, self.out, faces=False, gemini=True, review_format=FORMAT)
        self.send.assert_called_once()
        self.frames.assert_called_once()
        report = self.assert_profile_saved()
        self.assertIsNone(report["gemini"])
        self.assertTrue(report["warnings"])
        self.assertNotIn("private service diagnostics", json.dumps(report))

    def test_invalid_format_stops_before_checks_output_or_upload(self):
        for value in ("", "unknown-format", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                film_review.review(self.video, self.out, faces=False, gemini=True,
                                   review_format=value)
            self.assertFalse(self.out.exists())
        self.quality.assert_not_called()
        self.send.assert_not_called()

    def test_unspecified_format_preserves_report_and_upload_contract(self):
        local = film_review.review(self.video, self.out, faces=False)
        self.send.assert_not_called()
        self.assertNotIn("reviewProfile", local)
        remote = film_review.review(self.video, self.root / "second", faces=False,
                                    gemini=True, review_format=None)
        self.send.assert_called_once_with(self.video, allow_upload=True)
        self.assertNotIn("reviewProfile", remote)


if __name__ == "__main__":
    unittest.main()
