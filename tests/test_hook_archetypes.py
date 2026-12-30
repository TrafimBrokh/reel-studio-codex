"""Check the hook library shipped with the editing skill."""
import json
from pathlib import Path
import re
import unittest


ASSETS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/assets"
FORMATS = {"tutorial", "demo", "story", "review", "interview", "explainer"}


def wording(text):
    """Ignore cosmetic changes when comparing alternatives."""
    return tuple(re.findall(r"\w+", text.casefold()))


class HookArchetypes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hooks = json.loads((ASSETS / "hook_archetypes.json").read_text(encoding="utf-8"))

    def test_complete_entries(self):
        self.assertIsInstance(self.hooks, list)
        self.assertGreaterEqual(len(self.hooks), 6)
        for index, hook in enumerate(self.hooks):
            with self.subTest(index=index):
                self.assertIsInstance(hook, dict)
                for key in ("id", "name", "motive", "emotion", "opening", "camera",
                            "proof", "payoff", "avoid", "example"):
                    self.assertIsInstance(hook.get(key), str, key)
                    self.assertTrue(hook[key].strip(), key)
                self.assertRegex(hook["id"], r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
                formats = hook["formats"]
                self.assertIsInstance(formats, list)
                self.assertTrue(formats)
                for label in formats:
                    self.assertIn(label, FORMATS)
                self.assertEqual(len(formats), len(set(formats)))
                beats = hook["beats"]
                self.assertIsInstance(beats, list)
                self.assertTrue(3 <= len(beats) <= 5, beats)
                for beat in beats:
                    self.assertIsInstance(beat, str)
                    self.assertTrue(beat.strip())
                self.assertGreaterEqual(len({wording(beat) for beat in beats}), 2)

    def test_distinct_hooks(self):
        for key in ("id", "name", "opening", "example"):
            with self.subTest(field=key):
                seen = {}
                for hook in self.hooks:
                    value = wording(hook[key])
                    self.assertTrue(value, hook["id"])
                    self.assertNotIn(value, seen, f"{hook['id']} repeats {seen.get(value)}")
                    seen[value] = hook["id"]

    def test_each_format_has_contrasting_options(self):
        for label in sorted(FORMATS):
            choices = [hook for hook in self.hooks if label in hook["formats"]]
            for key in ("motive", "emotion"):
                with self.subTest(format=label, field=key):
                    self.assertGreaterEqual(len({wording(hook[key]) for hook in choices}), 2)
