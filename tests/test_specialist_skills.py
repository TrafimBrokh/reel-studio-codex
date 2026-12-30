"""Offline checks for the installed specialist skills and their public examples."""
import argparse
import json
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "plugins/reel-studio/skills"
EDIT = SKILLS / "edit"
SCRIPTS = EDIT / "scripts"
ENTRY_POINTS = {
    "screenplay": "screenplay.py",
    "motion-graphics": "hyperframes.py",
    "film-review": "film_review.py",
    "opening": "opening_review.py",
    "competitors": "competitors.py",
    "editor-memory": "director_memory.py",
    "covers": "covers.py",
    "publish-kit": "publish_kit.py",
    "sourcing": "scenes.py",
}


def skill(name):
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


class SpecialistSkills(unittest.TestCase):
    def test_installed_resources(self):
        descriptions = set()
        for name, script in ENTRY_POINTS.items():
            with self.subTest(skill=name):
                document = skill(name)
                header, body = document.split("\n---\n", 1)
                self.assertEqual(header.splitlines()[:2], ["---", "name: " + name])
                # The plugin uses one JSON-quoted YAML string for each description.
                description = json.loads(header.split("\ndescription: ", 1)[1])
                self.assertTrue(description.strip())
                self.assertNotIn(description, descriptions)
                descriptions.add(description)
                links = re.findall(r"\]\(([^ )\n]+)\)", body)
                self.assertIn("../edit/scripts/" + script, links)
                for target in links:
                    path = (SKILLS / name / target).resolve(strict=True)
                    self.assertIn(SKILLS, path.parents, target)
                    self.assertTrue(path.is_file(), target)

    def test_cli_examples_parse_without_running_actions(self):
        # Pass the examples as data to the real parser. Never execute Markdown as shell.
        class Parsed(Exception):
            pass

        parse_args = argparse.ArgumentParser.parse_args

        def check(parser, args=None, namespace=None):
            for example in examples:
                parse_args(parser, example)
            raise Parsed

        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            for name, script in ENTRY_POINTS.items():
                with self.subTest(skill=name):
                    examples = []
                    for line in skill(name).replace("\\\n", "").splitlines():
                        if line.startswith("python3 "):
                            _, executable, *args = shlex.split(line)
                            self.assertEqual(executable, "${S}/" + script)
                            examples.append(args)
                    self.assertTrue(examples)
                    main = runpy.run_path(str(SCRIPTS / script))["main"]
                    with patch.object(argparse.ArgumentParser, "parse_args", check), self.assertRaises(Parsed):
                        main()

    def test_bundled_examples_work_offline(self):
        with tempfile.TemporaryDirectory(prefix="reel skills ") as folder:
            work = Path(folder)

            def example(name, filename):
                data = skill(name).split("```json\n", 1)[1].split("\n```", 1)[0]
                (work / filename).write_text(data, encoding="utf-8")

            def run(name, *args):
                subprocess.run([sys.executable, "-B", SCRIPTS / ENTRY_POINTS[name], *args],
                               cwd=work, check=True, stdout=subprocess.DEVNULL, timeout=30)

            example("motion-graphics", "scene.json")
            run("motion-graphics", "scene", "--spec", "scene.json", "--html-only", "--out", "chart")
            self.assertTrue((work / "chart/index.html").is_file())
            self.assertFalse((work / "chart/insert.mp4").exists())
            run("screenplay", "--brief", EDIT / "assets/screenplay-example.json", "--out", "shoot", "--pick", "2")
            screenplay = json.loads((work / "shoot/script.json").read_text(encoding="utf-8"))
            lines = (work / "shoot/spoken.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, [shot["spoken"] for shot in screenplay["shots"]])
            self.assertEqual(lines[0], screenplay["hooks"][1]["spoken"])
            example("publish-kit", "copy.json")
            run("publish-kit", "--script", "shoot/script.json", "--copy", "copy.json", "--out", "drafts")
            kit = json.loads((work / "drafts/kit.json").read_text(encoding="utf-8"))
            self.assertEqual({p["platform"] for p in kit["posts"]}, {"instagram", "tiktok", "youtube"})
            self.assertFalse(kit["published"])
            self.assertFalse((work / "drafts/calendar.ics").exists())


if __name__ == "__main__":
    unittest.main()
