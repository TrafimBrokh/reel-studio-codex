"""Offline wording checks on synthetic scripts and brand notes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from screenplay_brand import brand_rules


RULES = {"channel": "Demo", "voice": "Dry, concise.", "avoid": ["hype", "Straße", "A+B"],
         "review": ["за день", "50%"], "cta": ["Try it!", "Сохрани"]}


def fenced(data):
    return "```reel-brand\n" + json.dumps(data) + "\n```\n"


class ScreenplayBrand(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="brand test ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.brand = self.work / "brand.md"
        self.brand.write_text("A private note\n" + fenced(RULES), encoding="utf-8")
        self.script = self.work / "scene.md"
        self.out = self.work / "report.json"

    def cli(self, *args, status=0):
        result = subprocess.run([sys.executable, "-B", SCRIPTS / "screenplay_brand.py",
                                 "--brand", self.brand, "--script", self.script, *args],
                                cwd=self.work, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if status == 2:
            self.assertFalse(result.stdout)
            self.assertIn("error:", result.stderr)
            return
        self.assertNotIn("private note", result.stdout)
        return json.loads(result.stdout)

    def test_phrase_matching_and_private_strict_report(self):
        self.script.write_text("# Hype\n\nHyper. AAAB. 150%\nSTRASSE! A+B, A+B.\n"
                               "За   ДЕНЬ?\n50%.\nСОХРАНИ.\n", encoding="utf-8")
        report = self.cli("--out", self.out, "--strict", status=1)
        self.assertEqual(report, json.loads(self.out.read_bytes()))
        self.assertEqual(report, self.cli())
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        self.assertEqual(report["lines_checked"], 5)
        self.assertEqual(report["avoid"], [{"line": 4, "phrase": "Straße"}, {"line": 4, "phrase": "A+B"}])
        self.assertEqual(report["review"], [{"line": 5, "phrase": "за день"}, {"line": 6, "phrase": "50%"}])
        self.assertEqual(report["cta"]["matches"], [{"line": 7, "phrase": "Сохрани"}])
        self.assertTrue(report["cta"]["matched_close"])
        self.assertTrue(report["needs_review"])
        self.assertIn("context", report["limitations"])

    def test_literal_punctuation_between_words_and_numbers(self):
        self.brand.write_text(fenced(dict(RULES, avoid=["—", "–"])), encoding="utf-8")
        self.script.write_text("Moving—now. Repeat 3–4 times.\nTry it!", encoding="utf-8")
        report = self.cli("--strict", status=1)
        self.assertEqual(report["avoid"], [{"line": 1, "phrase": "—"}, {"line": 1, "phrase": "–"}])

    def test_markdown_checks_only_selected_speech(self):
        self.script.write_text("# 50%\n- Say · Hype\n```\n> Hype\n```\n"
                               "> No edits.\n- [ ] Hype\n> TRY IT\\!\n- On screen · 50%\n",
                               encoding="utf-8")
        report = self.cli("--strict")
        self.assertEqual(report["lines_checked"], 2)
        self.assertFalse(report["needs_review"])
        self.assertEqual(report["cta"]["closing_line"], 8)
        self.assertFalse(self.out.exists())

    def test_json_uses_shot_numbers_and_ignores_alternatives(self):
        self.script = self.work / "script.json"
        data = {"hooks": [{"spoken": "Hype!"}], "shots": [{"spoken": "Hello!", "visual": "Hype."},
                {"spoken": "50%?"}, {"spoken": "Try it!", "super": "Hype!"}]}
        self.script.write_text(json.dumps(data), encoding="utf-8")
        report = self.cli("--strict", status=1)
        self.assertEqual(report["line_source"], "shot")
        self.assertFalse(report["avoid"])
        self.assertEqual(report["review"], [{"line": 2, "phrase": "50%"}])
        self.assertTrue(report["cta"]["matched_close"])

    def test_early_cta_does_not_cover_missing_close(self):
        self.script = self.work / "spoken.txt"
        self.script.write_text("Try it!\n\nСохранил.\n", encoding="utf-8")
        report = self.cli("--strict", status=1)
        self.assertFalse(report["cta"]["matched_close"])
        self.assertEqual(report["cta"]["closing_line"], 3)
        self.assertEqual(report["cta"]["matches"], [{"line": 1, "phrase": "Try it!"}])

    def test_requires_exactly_one_valid_fenced_object(self):
        good = fenced(RULES)
        invalid = ["", good.replace("reel-brand", "reel-brand-v2"), good[:-4], good * 2,
                   "````\n" + good + "````\n", good.replace('{"channel"', '{"channel":"x", "channel"'),
                   fenced([]), fenced(dict(RULES, other=0)), fenced(dict(RULES, channel=" ")),
                   fenced(dict(RULES, voice=None)), fenced(dict(RULES, review="claim")),
                   fenced(dict(RULES, avoid=["A", "a"])), fenced(dict(RULES, cta=["a\nb"]))]
        for key in ("avoid", "review", "cta"):
            invalid.extend(fenced(dict(RULES, **{key: v})) for v in ([], [1], [""], [None]))
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                brand_rules(data)

    def test_invalid_inputs_leave_no_output(self):
        for suffix, data in [(".md", b"# Only a header"), (".md", b"- [ ] Hype"),
                             (".txt", b"\xff"), (".txt", b"Hello\n" * 41), (".txt", b"x" * 501),
                             (".json", b'{"shots":[{}]}'), (".json", b'{"hooks":[]}')]:
            with self.subTest(data=data):
                self.script = self.work / ("invalid" + suffix)
                self.script.write_bytes(data)
                self.cli("--out", self.out, status=2)
                self.assertFalse(self.out.exists())
        self.brand.write_text("```reel-brand\n{\n```\n", encoding="utf-8")
        self.script.write_text('{"shots":[{"spoken":"ok"}]}', encoding="utf-8")
        self.cli("--out", self.out, status=2)
        self.assertFalse(self.out.exists())

    def test_untrusted_text_stays_data_and_files_are_never_replaced(self):
        self.script.write_text("$(touch marker)\nTry it!", encoding="utf-8")
        self.brand.write_text(fenced(dict(RULES, avoid=["$(touch marker)"])), encoding="utf-8")
        self.assertEqual(self.cli("--strict", status=1)["avoid"][0]["line"], 1)
        self.assertFalse((self.work / "marker").exists())
        self.out.write_bytes(b"keep")
        self.cli("--out", self.out, status=2)
        self.assertEqual(self.out.read_bytes(), b"keep")
        link = self.work / "link"
        link.symlink_to(self.work / "absent")
        self.cli("--out", link, status=2)
        self.assertFalse(link.exists())
