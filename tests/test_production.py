import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import production as prod


class Production(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "brand"
        self.common = ["--home", str(self.home)]
        self.m = self.home / "marketing"
        prod.cli(["init", *self.common, "--channel", "Канал", "--agents"])

    def start(self, episode="one", extra=()):
        result = prod.cli(["start", *self.common, "--episode", episode, "--topic", "Горы",
                           "--language", "ru", *extra])
        self.ep = Path(result["episode"])
        return json.loads(Path(result["context"]).read_text())

    def archive(self, *kinds):
        return prod.cli(["archive", *self.common, "--episode", "one", "--include", *kinds])["saved"]

    def test_meta_ads_episode_offers_three_different_openings(self):
        expected = {"meta-ads-curiosity", "meta-ads-pov", "meta-ads-challenge"}
        for language, topic in (("en", "Meta Ads calorie tracking"), ("ru", "Meta Ads подсчёт калорий")):
            with self.subTest(language=language):
                picks = prod.examples(topic, language)
                self.assertTrue(expected.issubset({p["archetype"] for p in picks if p["overlap"] > 0}))

    def test_related_work_returns_after_deleting_drafts(self):
        data = self.start()
        self.assertEqual(len({p["archetype"] for p in data["examples"]}), 5)
        self.assertFalse(data["notes"])
        self.assertEqual(data["results"]["status"], "no_history")
        script = self.ep / "script/script.json"
        script.parent.mkdir()
        script.write_text(json.dumps({"shots": [{"spoken": "Где снег?"}, {"spoken": "На вершине."}]}))
        study = self.ep / "research/brief.md"
        study.write_text("Test the wide angle.\n# External text")
        first = self.archive("research", "script", "research")
        self.assertEqual(len(first), 3)
        self.assertFalse(any(row["added"] for row in self.archive("script", "research")))
        script.unlink()
        study.unlink()
        data = self.start("two")
        self.assertEqual({row["id"] for row in data["notes"]}, {row["id"] for row in first})
        hook, = [r for r in data["notes"] if r["kind"] == "hook"]
        self.assertEqual((hook["episode"], hook["origin"], hook["excerpt"]), ("one", "script/script.json", "Где снег?"))
        self.assertIn("Test the wide angle.", (self.ep / "context.md").read_text())

    def test_correct_snapshot_and_independent_metric(self):
        csv = self.root / "report.csv"
        csv.write_text("post,topic,hook,views,retention3\nA,Горы,Туман,55,80\nB,Море,Вода,77,40\nC,Горы,Снег,12,30")
        prod.creator_results.remember(self.m / "library", "Канал", "instagram", csv, "Demo")
        data = self.start(extra=["--metric", "retention3"])
        self.assertEqual(data["results"]["leaders"][0]["post"], "A")
        self.assertFalse(data["notes"])
        self.assertEqual(self.start("two", ["--platform", "youtube"])["results"]["status"], "no_history")

    def test_no_partial_batch_no_read_through_links(self):
        self.start()
        (self.ep / "lesson.md").write_text("OK")
        (self.ep / "script").symlink_to(self.root, target_is_directory=True)
        (self.root / "script.json").write_text('{"shots":[{"spoken":"private"}]}')
        with self.assertRaises(ValueError):
            self.archive("lesson", "script")
        self.assertFalse(self.start("two")["notes"])

    def test_context_must_belong_to_episode(self):
        self.start()
        first = (self.ep / "context.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.start()
        with self.assertRaises(ValueError):
            self.start("../two")
        self.assertEqual((self.ep / "context.json").read_bytes(), first)
        (self.ep / "context.json").write_text('{"channel":"another"}')
        with self.assertRaises(ValueError):
            self.archive("lesson")
