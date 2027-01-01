"""Exercise the offline hook catalogue CLI from outside the plugin directory."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/hook_library.py"


class HookLibrary(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def invoke(self, *args, reject=False):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], cwd=self.work,
                                capture_output=True, encoding="utf-8", timeout=15)
        if reject:
            self.assertNotEqual(result.returncode, 0, args)
            self.assertTrue(result.stderr.strip(), args)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def matches(self, *args):
        matches = json.loads(self.invoke(*args))["matches"]
        self.assertIsInstance(matches, list)
        return matches

    def test_exact_lookup_and_stable_limit(self):
        rows = self.matches()
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(len(rows), len(by_id))
        self.assertIn("missing-step", by_id)
        self.assertEqual(self.matches("--id", "visible-delta"), [by_id["visible-delta"]])
        self.assertEqual(self.matches("--limit", "1"), rows[:1])
        self.assertEqual(list(self.work.iterdir()), [])

    def test_case_insensitive_substring_and_no_hits(self):
        matches = self.matches("--query", "iBle-DeLt")
        self.assertIn("visible-delta", {row["id"] for row in matches})
        self.assertNotIn("missing-step", {row["id"] for row in matches})
        self.assertEqual(self.matches("--query", "unmatched-fixture-92348"), [])

    def test_meta_ads_briefs_include_opening_and_proof(self):
        cards = self.matches("--query", "Meta Ads", "--format", "demo", "--topic", "Meal logging")
        by_name = {row["name"]: row for row in cards}
        self.assertTrue({"Curiosity", "POV", "Challenge"}.issubset(by_name))
        self.assertIn("What happens when AI tracks everything I eat for a day?", by_name["Curiosity"]["opening"])
        for name in ("Curiosity", "POV", "Challenge"):
            card = by_name[name]
            self.assertEqual(card["brief"]["hook"]["archetype"], "meta-ads-" + name.lower())
            self.assertEqual(card["brief"]["evidence_needed"], card["proof"])
        self.assertIn("kcal", by_name["Challenge"]["brief"]["evidence_needed"])

    def test_format_and_emotion_filter_together_before_limit(self):
        rows = self.matches()
        tutorials = [row for row in rows if "tutorial" in row["formats"]]
        self.assertTrue(tutorials)
        self.assertLess(len(tutorials), len(rows))
        self.assertEqual(self.matches("--format", "tutorial"), tutorials)
        emotion = tutorials[-1]["emotion"]
        expected = [row for row in tutorials if row["emotion"] == emotion]
        args = ["--format", "tutorial", "--emotion", emotion]
        self.assertEqual(self.matches(*args), expected)
        self.assertEqual(self.matches(*args, "--limit", "1"), expected[:1])

    def test_topic_briefs_are_per_match_and_preserve_literal_text(self):
        topic = "Кофе {sample} & tea"
        rows = self.matches("--limit", "2", "--topic", topic)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIsInstance(row["brief"], dict)
            self.assertIn(topic, json.dumps(row["brief"], ensure_ascii=False))
        self.assertNotEqual(rows[0]["brief"], rows[1]["brief"])

    def test_invalid_arguments_never_create_output(self):
        out = self.work / "invalid.json"
        for args in (("--id", "missing"), ("--format", "unknown"), ("--limit", "0"),
                     ("--limit", "-1"), ("--limit", "1.5")):
            with self.subTest(args=args):
                self.invoke(*args, "--out", out.name, reject=True)
                self.assertFalse(out.exists())

    def test_export_is_private_and_never_replaces_existing_file(self):
        out = self.work / "short list.json"
        self.invoke("--id", "missing-step", "--out", out.name)
        original = out.read_bytes()
        self.assertEqual(json.loads(original)["matches"], self.matches("--id", "missing-step"))
        self.assertEqual(out.stat().st_mode & 0o077, 0)
        self.invoke("--id", "visible-delta", "--out", out.name, reject=True)
        self.assertEqual(out.read_bytes(), original)

    def test_export_refuses_dangling_symlink(self):
        target = self.work / "unexpected.json"
        link = self.work / "link.json"
        link.symlink_to(target)
        self.invoke("--out", link.name, reject=True)
        self.assertTrue(link.is_symlink())
        self.assertFalse(target.exists())
