"""Private verdict files, local checklist import and explicit issue history."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import review_loop


class ReviewLoop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.report = dict(
            quality=dict(duration=3, width=320, height=480, fps=30, samples=90, issues=[],
                         summary=dict(errors=0, warnings=0, truncated=False)),
            director=dict(duration=3, audio=True, recommendations=[]))
        self.form = review_loop.template()
        self.form["checks"] = dict.fromkeys(self.form["checks"], "pass")
        self.form["notes"] = [dict(id="read", category="legibility", priority="high", start=1, end=2,
                                   issue="Dial covered", action="Move label")]

    def record(self, name, prior=None, **options):
        dest = self.root / name
        dest.mkdir()
        return review_loop.record(self.report, dest, manual=self.form,
                                  previous=self.root / prior if prior else None, **options)

    def test_recurring_missing_then_resolved_across_multiple_passes(self):
        first = self.record("a", cut="dial")
        issue = first["priority"]["id"]
        self.assertEqual(first["changes"]["new"], [issue])
        self.form["notes"][0].update(start=.9, end=2.2)
        second = self.record("b", "a")
        self.assertEqual(second["changes"]["open"], [issue])
        self.assertEqual(second["cut"], "dial")
        self.form["notes"] = []
        third = self.record("c", "b")
        self.assertEqual(third["verdict"], "incomplete")
        self.assertEqual(third["changes"]["unconfirmed"], [issue])
        fourth = self.record("d", "c", resolved=[issue])
        self.assertEqual(fourth["changes"]["resolved"], [issue])
        self.assertEqual(fourth["verdict"], "ready")
        self.assertEqual(self.record("e", "d")["changes"]["unconfirmed"], [])

    def test_cannot_resolve_current_or_unseen_findings_or_switch_cuts(self):
        issue = self.record("a", cut="dial")["priority"]["id"]
        for i, options in enumerate([dict(cut="other"), dict(resolved=[issue]),
                                     dict(resolved=["not-seen"]), dict(resolved=[issue, issue])]):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.record(str(i), "a", **options)
        with self.assertRaises(ValueError):
            self.record("other", "absent")

    def test_producer_delivery_without_prior_verdict(self):
        folder = self.root / "legacy"
        folder.mkdir()
        (folder / "delivery.json").write_text('{"cut":"dial","schema":1}')
        row = self.record("new", "legacy", cut="dial")
        self.assertTrue(any("no issue history" in w for w in row["warnings"]))
        with self.assertRaises(FileExistsError):
            review_loop.record(self.report, self.root / "new")

    def test_template_includes_only_approved_review_ids(self):
        rules = dict(stages={"review": [dict(id="dial", note="Private creative detail")]})
        with patch("director_memory.checklist", return_value=rules) as call:
            form = review_loop.cli(["template", "--channel", "demo", "--out", str(self.root / "check")])
            call.assert_called_once_with("demo", None, stages=("review",))
        value = Path(form["manual"]).read_text()
        self.assertNotIn("Private creative detail", value)
        self.assertEqual(json.loads(value)["rules"], {"dial": "unknown"})
        with self.assertRaises(ValueError):
            review_loop.template(library=self.root)

    def test_cli_writes_local_files_and_quotes_untrusted_notes(self):
        self.form["notes"][0]["issue"] = "`` [a](./other) <img src=x>"
        (self.root / "report.json").write_text(json.dumps(self.report))
        (self.root / "manual.json").write_text(json.dumps(self.form))
        args = ["review", str(self.root / "report.json"), "--manual", str(self.root / "manual.json"),
                "-o", str(self.root / "result")]
        result = review_loop.cli(args)
        self.assertEqual(result["verdict"], "recut")
        self.assertNotIn("<img", json.dumps(result))
        self.assertIn("``` `` [a](./other) <img src=x> ```", Path(result["sheet"]).read_text())
        self.assertEqual(json.loads(Path(result["report"]).read_text())["export"]["fps"], 30)
        with self.assertRaises(FileExistsError):
            review_loop.cli(args)

    def test_invalid_manual_does_not_consume_the_requested_folder(self):
        report = self.root / "report.json"
        report.write_text(json.dumps(self.report))
        manual = self.root / "manual.json"
        out = self.root / "new"
        for text in ('{"checks":{},"checks":{}}', '{"checks":{"audio":NaN}}', '{"checks":{"x":"ok"}}'):
            manual.write_text(text)
            with self.assertRaises(ValueError):
                review_loop.cli(["review", str(report), "--manual", str(manual), "-o", str(out)])
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
