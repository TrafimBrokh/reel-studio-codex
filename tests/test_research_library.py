import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import production


class ResearchLibrary(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "channel"
        self.src = self.root / "posts.csv"
        self.common = ["--home", str(self.home)]
        production.cli(["init", *self.common, "--channel", "North"])
        self.args = ["collect", *self.common, "--topic", "Balloon", "--observed", "2026-02-01",
                     "--dataset", str(self.src)]

    def test_results_without_raw_source_data(self):
        self.src.write_text("handle,views,url,caption\nnorth,150,https://www.instagram.com/reel/ABC12345/?token=x,SECRET\n"
                            "north,50,,Private\nnorth,11,,Other\nsouth,5,,Other\n")
        batch = production.cli(self.args)
        self.assertEqual(len(batch["saved"]), 1)
        self.assertFalse(production.cli(self.args)["saved"][0]["added"])
        self.src.unlink()
        doc = production.cli(["start", *self.common, "--episode", "two", "--topic", "Balloon"])
        context = json.loads(Path(doc["context"]).read_text())
        self.assertEqual(context["results"]["status"], "no_history")
        note, = context["notes"]
        self.assertEqual(note["id"], batch["saved"][0]["id"])
        self.assertIn("ABC12345", note["excerpt"])
        self.assertNotIn("SECRET", note["excerpt"])
        self.assertNotIn("token", note["excerpt"])
        self.assertEqual(json.loads(note["excerpt"])["median"], 50)

    def test_insufficient_evidence_and_links(self):
        self.src.write_text("handle,views\nflat,55\nflat,55\n")
        self.assertEqual(production.cli(self.args)["saved"], [])
        self.src.unlink()
        self.src.symlink_to(self.home / "brand.md")
        with self.assertRaises(ValueError):
            production.cli(self.args)
