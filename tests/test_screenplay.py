"""Offline CLI checks for the bundled screenplay brief."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EDIT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
EXAMPLE = EDIT / "assets/screenplay-example.json"
sys.path.insert(0, str(EDIT / "scripts"))
from screenplay_timing import timings
from voiceover import cues


class Screenplay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="screenplay test ")
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "script"

    def cli(self, brief=EXAMPLE, *args):
        return subprocess.run(
            [sys.executable, "-B", EDIT / "scripts/screenplay.py", "--brief", brief,
             "--out", self.out, *args], capture_output=True, text=True, timeout=10)

    def test_selected_hook_and_timed_beats(self):
        brief = json.loads(EXAMPLE.read_bytes())
        result = self.cli(EXAMPLE, "--pick", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        script = json.loads((self.out / "script.json").read_bytes())
        self.assertEqual(script["pick"], 2)
        self.assertEqual(len(script["hooks"]), 5)
        self.assertEqual(script["setup"], brief["setup"])
        self.assertEqual(script["seconds"], brief["seconds"])
        expected = [brief["hooks"][1], *brief["beats"]]
        self.assertEqual(len(script["shots"]), len(expected))
        end = 0
        for shot, source in zip(script["shots"], expected):
            self.assertEqual(shot["start"], end)
            self.assertGreater(shot["end"], end)
            end = shot["end"]
            for key in ("visual", "spoken", "super"):
                self.assertEqual(shot[key], source[key])
        self.assertEqual(end, brief["seconds"])
        self.assertIn(expected[0]["spoken"], (self.out / "script.md").read_text(encoding="utf-8"))

    def test_russian_utterances_and_private_metadata(self):
        brief = json.loads(EXAMPLE.read_bytes())
        brief.update(language="ru", title="Переход ладонью", brand="![x](image) <img>")
        brief["hooks"][0]["spoken"] = "Один переход, две рубашки."
        brief["beats"][0]["spoken"] = "Закрой объектив ладонью."
        brief["beats"][1]["spoken"] = "Смени рубашку. Начни второй дубль с закрытым объективом."
        brief["beats"][2]["spoken"] = "Склей два тёмных кадра."
        brief["beats"][3]["spoken"] = "Попробуй с курткой."
        path = self.out.parent / "brief.json"
        path.write_text(json.dumps(brief), encoding="utf-8")
        result = self.cli(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = [s["spoken"] for s in [brief["hooks"][0]] + brief["beats"]]
        self.assertEqual((self.out / "spoken.txt").read_text(encoding="utf-8").splitlines(), expected)
        self.assertEqual([text for _, _, text in cues(self.out / "narration.srt")], expected)
        sheet = (self.out / "script.md").read_text(encoding="utf-8")
        self.assertIn("Сценарий и план съёмки", sheet)
        self.assertNotIn("![x]", sheet)
        self.assertNotIn("<img>", sheet)

    def test_rounding_keeps_short_shot_and_rejects_dense_body(self):
        lines = ["go " * n for n in (4, 11, 1, 11)]
        self.assertEqual(timings(lines, 16, 104)[2], (8.65, 9.65))
        with self.assertRaisesRegex(ValueError, "Shorten"):
            timings(lines, 15, 104)

    def test_invalid_inputs_leave_no_directory(self):
        path = self.out.parent / "brief.json"
        for case in ("duplicate", "fact", "overlong", "pick"):
            with self.subTest(case=case):
                brief = json.loads(EXAMPLE.read_bytes())
                if case == "duplicate":
                    brief["hooks"][1]["spoken"] = brief["hooks"][0]["spoken"]
                elif case == "fact":
                    brief["beats"][0]["fact"] = len(brief["facts"]) + 1
                elif case == "overlong":
                    brief["beats"][0]["spoken"] = "Read this aloud. " * 20
                path.write_text(json.dumps(brief), encoding="utf-8")
                args = ["--pick", "6"] if case == "pick" else []
                result = self.cli(path, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(self.out.exists())

    def test_existing_directory_untouched(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.out / "script.json"
        original = path.read_bytes()
        self.assertEqual(json.loads(original)["pick"], json.loads(EXAMPLE.read_bytes())["pick"])
        self.assertNotEqual(self.cli(EXAMPLE, "--pick", "2").returncode, 0)
        self.assertEqual(path.read_bytes(), original)
