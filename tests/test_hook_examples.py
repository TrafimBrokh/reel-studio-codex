"""Portable checks of the bilingual opening bank and offline lookup."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

EDIT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(EDIT / "scripts"))
import hook_examples
from screenplay_timing import timings


class HookExamples(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="hook search ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def cli(self, *args, status=0):
        result = subprocess.run([sys.executable, "-B", EDIT / "scripts/hook_examples.py", *args],
                                capture_output=True, encoding="utf-8", cwd=self.work, timeout=15)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if not status:
            return json.loads(result.stdout)
        self.assertFalse(result.stdout)

    def test_library_has_distinct_examples_for_every_archetype(self):
        cards = hook_examples.load_cards()
        rows = self.cli()["matches"]
        self.assertGreaterEqual(len(rows), 255)
        self.assertEqual({row["archetype"] for row in rows}, set(cards))
        for key in ("en", "ru", "proof", "id"):
            self.assertEqual(len({row[key].casefold() for row in rows}), len(rows))
        for row in rows:
            self.assertTrue(row["id"].startswith(row["archetype"] + "-"))
            self.assertRegex(row["ru"], "[а-яА-Я]")
            self.assertRegex(row["en"], "[A-Za-z]")
            self.assertGreater(len(row["proof"].split()), 5)
            for key in ("en", "ru"):
                self.assertLessEqual(timings([row[key], "test", "end"], 20, 150)[0][1], 4)
        self.assertFalse(list(self.work.iterdir()))

    def test_cross_language_search_then_filter_and_limit(self):
        found = self.cli("--query", "СУБТИТР", "--language", "en", "--limit", "1")
        self.assertEqual(len(found["matches"]), 1)
        self.assertGreater(found["total"], 1)
        row = found["matches"][0]
        self.assertNotIn("ru", row)
        both = self.cli("--archetype", row["archetype"], "--id", row["id"])["matches"]
        self.assertEqual(len(both), 1)
        self.assertIn("субтитр", both[0]["ru"].casefold())
        self.assertEqual(both[0]["en"], row["en"])
        self.assertNotIn("en", self.cli("--id", row["id"], "--language", "ru")["matches"][0])
        self.assertEqual(self.cli("--id", row["id"], "--query", "zqxcn")["total"], 0)

    def test_short_variants_for_each_archetype(self):
        brief = self.cli("--max-seconds", "1.7")["matches"]
        self.assertEqual({row["archetype"] for row in brief}, set(hook_examples.load_cards()))
        for row in brief:
            for key in ("en", "ru"):
                self.assertLessEqual(timings([row[key], "test", "end"], 20, 150)[0][1], 1.7)
        self.cli("--max-seconds", "nan", status=2)

    def test_meta_ads_search_in_both_languages(self):
        rows = self.cli("--query", "Meta Ads")["matches"]
        self.assertEqual(rows, self.cli("--query", "meta-ads")["matches"])
        for name in ("curiosity", "pov", "challenge"):
            group = [r for r in rows if r["archetype"] == "meta-ads-" + name]
            self.assertGreaterEqual(len(group), 2)
            self.assertEqual(group, self.cli("--archetype", "meta-ads-" + name)["matches"])
        challenge = self.cli("--query", "Meta Ads Challenge", "--language", "ru")["matches"]
        self.assertIn("Угадает ли ИИ, сколько здесь калорий?", [r["ru"] for r in challenge])

    def test_invalid_requests_and_exclusive_output(self):
        out = self.work / "shortlist.json"
        for args in (("--id", "bad"), ("--archetype", "bad"), ("--language", "xx"), ("--limit", "0")):
            with self.subTest(args=args):
                self.cli(*args, "--out", out, status=2)
                self.assertFalse(out.exists())
        original = self.cli("--id", "visible-delta-01", "--out", out)
        self.assertFalse(out.stat().st_mode & 0o077)
        self.cli("--out", out, status=2)
        self.assertEqual(json.loads(out.read_bytes()), original)

    def test_rejects_bad_metadata_duplicate_examples_and_slow_lines(self):
        cards = hook_examples.load_cards()
        first, second = hook_examples.load_examples(cards)[:2]
        for change in ({"archetype": "missing"}, {"id": 2}, {"ru": first["ru"]}, {"proof": ""},
                       {"en": "word " * 22}, {"extra": True}):
            with self.subTest(change=change), patch.object(
                    hook_examples, "read_rows", return_value=[first, dict(second, **change)]):
                with self.assertRaises(ValueError):
                    hook_examples.load_examples(cards)
