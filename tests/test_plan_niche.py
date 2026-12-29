"""Offline niche generation and compatibility with weekly briefs."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import content_plan


class Niche(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "first draft"

    def generate(self, topic, *extra):
        with patch("content_plan.fetch", side_effect=AssertionError), contextlib.redirect_stdout(io.StringIO()):
            content_plan.main(["--niche", topic, "--out", str(self.out), "--start", "2028-02-25", *extra])
        return json.loads((self.out / "plan.json").read_text())

    def test_week(self):
        plan = self.generate("  Home   Espresso ")
        self.assertEqual(plan["niche"], "Home Espresso")
        self.assertEqual(plan["evidence"][0]["quote"], plan["niche"])
        days = plan["days"]
        self.assertEqual(days[-1]["date"], "2028-03-02")
        self.assertEqual(len({d["hook"] for d in days}), 7)
        self.assertIn("grind size", days[4]["caption"])
        for day in days:
            self.assertEqual(day["source_id"], "N1")
            self.assertIn("Home Espresso", day["caption"])
            self.assertTrue(day["caption"].endswith(day["cta"]))
            self.assertEqual(len(day["shots"]), 4)
            self.assertEqual(day["shots"][-1]["end"], day["duration"])
        self.assertNotIn("page", (self.out / "plan.md").read_text())
        self.assertEqual((self.out / "week.ics").read_text().count("CLASS:PRIVATE"), 7)

    def test_unknown_niche_russian_and_untrusted_text(self):
        plan = self.generate("Керамика {p} <img>", "--lang", "ru")
        self.assertIn("Керамика {p} <img>", plan["days"][0]["hook"])
        brief = (self.out / "plan.md").read_text()
        self.assertNotIn("<img>", brief)
        self.assertNotIn("цитат", brief)
        self.assertIn("Черновик по заданной теме", brief)

    def test_reject_ambiguous_sources(self):
        for args in [(" ",), ("!!",), ("a" * 121,), ("coffee", "--product", "P"), ("a", "--page", "x")]:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.generate(*args)
            self.assertFalse(self.out.exists())
