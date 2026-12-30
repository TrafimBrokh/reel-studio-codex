"""Offline competitor research from input to private, reviewable brief."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import competitors


class Competitors(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.out = self.root / "research"
        self.data = self.root / "examples.csv"
        self.data.write_text(
            "handle,views,type,caption,url\n"
            "one,100,Video,Save next,https://www.instagram.com/reel/abc/?hidden=true\n"
            "one,20,Video,,\none,10,Video,,\n"
            "two,50,Video,Save now,https://untrusted.invalid/secret\n"
            "two,20,Video,,\ntwo,10,Video,,\n", encoding="utf-8")
        self.media = self.root / "media.json"
        api = patch.object(competitors.ig_scrape, "run_once")
        self.request = api.start()
        self.addCleanup(api.stop)

    def cli(self, *args):
        argv = ["competitors", "--out", str(self.out), "--niche", "coffee", "--metric", "views", *map(str, args)]
        log = io.StringIO()
        with patch.object(sys, "argv", argv), contextlib.redirect_stderr(log), contextlib.redirect_stdout(log):
            competitors.main()
        return log.getvalue()

    def report(self):
        return json.loads((self.out / "report.json").read_text(encoding="utf-8"))

    def test_synthesis_links_paired_evidence(self):
        (self.root / "a.json").write_text('[{"start":0.1,"end":2,"text":"Why does this happen?"}]')
        (self.root / "b.srt").write_text("1\n00:00:00,800 --> 00:00:02,200\nЧто изменилось?\n", encoding="utf-8")
        self.media.write_text(json.dumps({"1": {"transcript": "a.json"}, "4": {"transcript": "b.srt"}}))
        self.cli("--dataset", self.data, "--media", self.media)
        result = self.report()
        self.assertIn(dict(category="hook", label="question", rows=[1, 4], typical_rows=[]), result["patterns"])
        self.assertIn(dict(category="caption keyword", label="save", rows=[1, 4], typical_rows=[]), result["patterns"])
        self.assertIn(dict(category="format", label="reel", rows=[1, 4], typical_rows=[2, 5]), result["patterns"])
        self.assertEqual(len(set(result["ideas"])), 2)
        card = result["pairs"][0]
        self.assertEqual((card["standout"]["breakout"], card["typical"]["row"]), (5, 2))
        self.assertEqual(card["typical"]["opening"]["source"], "missing")
        brief = (self.out / "brief.md").read_text(encoding="utf-8")
        self.assertIn("0.8–2.2 s", brief)
        self.assertIn("grind size", brief)
        self.assertNotIn("hidden", card["standout"]["url"])
        self.assertNotIn("untrusted", str(result))
        self.assertNotIn(str(self.root), str(result))
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        self.request.assert_not_called()

    def test_no_speech_from_untrusted_dataset_fields(self):
        export = self.root / "posts.json"
        export.write_text(json.dumps({"items": [
            {"ownerUsername": "one", "videoViewCount": n, "caption": "What if?",
             "clip": "fake.mp4", "transcript": "/private/file.json"} for n in (100, 5)]}))
        self.cli("--dataset", export)
        report = self.report()
        self.assertEqual(report["pairs"][0]["hook"], "unknown")
        self.assertTrue(report["pairs"][0]["standout"]["low_confidence"])
        self.assertFalse(report["patterns"])
        self.assertNotIn("private", str(report))
        self.request.assert_not_called()

    def test_guardrails_before_read_or_charge(self):
        for row, name in (("9", "fake.srt"), ("1", "../escape.srt"), ("1", "https://invalid/test.json")):
            self.media.write_text(json.dumps({row: {"transcript": name}}))
            with self.assertRaises(SystemExit):
                self.cli("--dataset", self.data, "--media", self.media)
        self.assertIn("Preview only", self.cli("--handles", "@one"))
        for args in (["--handles", "@one", "--execute"],
                     ["--handles", "@one", "--execute", "--max-usd", "nan"],
                     ["--handles", "@one", "--exec", "--max-usd", "2"],
                     ["--dataset", self.data, "--execute", "--max-usd", "2"]):
            with self.assertRaises(SystemExit):
                self.cli(*args)
        self.assertFalse(self.out.exists())
        self.request.assert_not_called()

    @patch.dict(os.environ, {"APIFY_TOKEN": "mock-only"})
    def test_reserve_before_billing_and_reuse_saved_rows(self):
        args = ["--handles", "@One", "one", "none", "--execute", "--max-usd", "1.25"]
        self.request.return_value = [{"ownerUsername": "one", "videoViewCount": n} for n in (80, 10, 5)]
        output = self.cli(*args)
        self.assertEqual(self.request.call_args.args[1]["username"], ["one", "none"])
        self.assertEqual(self.request.call_args.args[2], "1.25")
        self.assertEqual(self.report()["coverage"], {"one": 3, "none": 0})
        for path in self.out.rglob("*"):
            if not path.is_file():
                continue
            self.assertNotIn("mock-only", path.read_text(encoding="utf-8") + output)
        with self.assertRaises(SystemExit):
            self.cli(*args)
        dataset = self.out / "dataset.json"
        self.out = self.root / "rerun"
        self.cli("--dataset", dataset)
        self.assertEqual(self.report()["summary"]["pairs"], 1)
        self.request.assert_called_once()

    def test_private_handle_list_and_image_links(self):
        names = self.root / "accounts.md"
        names.write_text("# Examples\n- @sample\n", encoding="utf-8")
        args = ["--handles-file", names, "--image-links"]
        self.assertIn("No request sent", self.cli(*args))
        with self.assertRaises(SystemExit):
            self.cli("--dataset", self.data, "--image-links")
        self.request.assert_not_called()
        self.request.return_value = [
            dict(ownerUsername="sample", type="Image", videoViewCount=50, timestamp="2025-02-31T37:42:00Z",
                 displayUrl="https://i.cdninstagram.com/a.jpg?signature=test"),
            dict(ownerUsername="sample", type="Short", videoViewCount=10, timestamp="2025-02-28T13:42:00Z"),
            dict(ownerUsername="sample", type="Image", videoViewCount=1)]
        with patch.dict(os.environ, {"APIFY_TOKEN": "mock-only"}):
            self.cli(*args, "--execute", "--max-usd", "1.25")
        self.assertTrue(self.request.call_args.kwargs["image_links"])
        self.assertEqual(self.request.call_args.args[1]["username"], ["sample"])
        report = self.report()
        self.assertIsNone(report["pairs"][0]["standout"]["timestamp"])
        self.assertEqual(report["pairs"][0]["typical"]["timestamp"], "2025-02-28T13:42:00Z")
        self.assertNotIn("signature", str(report))
        for page in self.out.rglob("*.md"):
            self.assertNotIn("signature", page.read_text(encoding="utf-8"))

    @patch.dict(os.environ, {"APIFY_TOKEN": "mock-only"})
    def test_uncertain_run_never_retries(self):
        self.request.side_effect = SystemExit("Uncertain")
        for _ in range(2):
            with self.assertRaises(SystemExit):
                self.cli("--handles", "one", "--execute", "--max-usd", "0.05")
        self.request.assert_called_once()
        self.assertTrue((self.out / "request.json").exists())
        self.assertFalse((self.out / "dataset.json").exists())


if __name__ == "__main__":
    unittest.main()
