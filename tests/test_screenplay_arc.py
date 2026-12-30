"""Offline checks for opening choices, emotional progression and on-camera proof."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

EDIT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(EDIT / "scripts"))
import screenplay


def brief():
    return json.loads((EDIT / "assets/screenplay-example.json").read_bytes())


def arc():
    data = brief()
    openings = [("visible-delta", 2), ("repaired-mistake", 3), ("missing-step", 1),
                ("quiet-detail", 3), ("prediction-pause", 2)]
    for hook, (tag, number) in zip(data["hooks"], openings):
        hook.update(archetype=tag, proof_beat=number, emotion="Curiosity")
    for beat, emotion in zip(data["beats"], ("Focus", "Surprise", "Clarity", "Confidence")):
        beat["emotion"] = emotion
    return data


class ScreenplayArc(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="screenplay arc ")
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "sheet"

    def cli(self, data, *args):
        path = self.out.parent / "brief.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return subprocess.run([sys.executable, "-B", EDIT / "scripts/screenplay.py",
                               "--brief", path, "--out", self.out, *args],
                              capture_output=True, text=True, timeout=10)

    def test_selected_proof_maps_body_beat_to_shot_and_source_fact(self):
        data = arc()
        # Reorder the fact list so a beat number cannot double as a fact number.
        data["facts"].reverse()
        for beat in data["beats"][:-1]:
            beat["fact"] = len(data["facts"]) + 1 - beat["fact"]
        result = self.cli(data, "--require-arc", "--pick", "4")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["pick"], 4)
        script = json.loads((self.out / "script.json").read_bytes())
        self.assertEqual(script["shots"][0]["archetype"], "quiet-detail")
        self.assertEqual(script["shots"][0]["proof_fact"], 1)
        for hook in script["hooks"]:
            self.assertEqual(hook["proof_fact"], data["beats"][hook["proof_beat"] - 1]["fact"])
        sheet = (self.out / "script.md").read_text(encoding="utf-8")
        self.assertIn("Proof in shot 4 · Fact 1", sheet)
        marked = [part for part in sheet.split("### ") if "Check the opening promise" in part]
        self.assertEqual(len(marked), 1)
        self.assertTrue(marked[0].startswith("4. "))

    def test_optional_metadata_is_escaped_and_never_spoken(self):
        data = brief()
        data["hooks"][0].update(reason="Compare ![palm](image)", emotion="Wonder <img>")
        data["beats"][0]["emotion"] = "Doubt <script>"
        result = self.cli(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        script = json.loads((self.out / "script.json").read_bytes())
        self.assertEqual(script["shots"][0]["reason"], data["hooks"][0]["reason"])
        sheet = (self.out / "script.md").read_text(encoding="utf-8")
        for text in ("Compare", "Wonder", "Doubt"):
            self.assertIn(text, sheet)
            for name in ("spoken.txt", "narration.srt"):
                self.assertNotIn(text, (self.out / name).read_text(encoding="utf-8"))
        for raw in ("![palm]", "<img>", "<script>"):
            self.assertNotIn(raw, sheet)

    def test_strict_mode_rejects_missing_arc_before_writing(self):
        result = self.cli(brief(), "--require-arc")
        self.assertEqual(result.returncode, 2)
        self.assertIn("archetype", result.stderr)
        self.assertFalse(self.out.exists())

    def test_optional_entries_still_need_valid_paired_evidence(self):
        for fields in ({"proof_beat": 1}, {"archetype": "quiet-detail"},
                       {"archetype": "unknown-card", "proof_beat": 1},
                       {"reason": "first\nsecond"}, {"emotion": []}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                data = brief()
                data["hooks"][-1].update(fields)
                screenplay.prepare(data)

    def test_unselected_hook_cannot_point_to_close_or_invalid_index(self):
        for number in (True, 1.0, "1", 0, -1, len(brief()["beats"])):
            with self.subTest(number=number), self.assertRaisesRegex(ValueError, "proof_beat"):
                data = arc()
                data["beats"][-1]["fact"] = 1
                data["hooks"][-1]["proof_beat"] = number
                screenplay.prepare(data, require_arc=True)

    def test_strict_mode_checks_every_alternative_and_closing_emotion(self):
        data = arc()
        data["hooks"][-1]["archetype"] = data["hooks"][0]["archetype"]
        with self.assertRaisesRegex(ValueError, "archetype"):
            screenplay.prepare(data, require_arc=True)
        data = arc()
        del data["beats"][-1]["emotion"]
        with self.assertRaisesRegex(ValueError, "emotion"):
            screenplay.prepare(data, require_arc=True)
        for beat in data["beats"]:
            beat["emotion"] = "Focus"
        data["hooks"][-1]["emotion"] = "FOCUS!"
        with self.assertRaisesRegex(ValueError, "emotion"):
            screenplay.prepare(data, require_arc=True)
