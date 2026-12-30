"""Offline end-to-end checks for local publishing drafts."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
PLATFORMS = ("instagram", "tiktok", "youtube")


class PublishKit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="publish kit ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "ready to review"
        self.script = self.root / "field notes.txt"
        self.script.write_text("Try a longer shutter speed for waterfalls.", encoding="utf-8")

    def write_json(self, name, data):
        path = self.root / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", SCRIPTS / "publish_kit.py", "--out", self.out, *args],
                              capture_output=True, encoding="utf-8", timeout=10)

    def drafts(self, *args):
        result = self.cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        kit = json.loads((self.out / "kit.json").read_bytes())
        self.assertEqual(kit["status"], "draft")
        self.assertIs(kit["published"], False)
        self.assertIs(summary["published"], False)
        self.assertEqual(summary["drafts"], len(kit["posts"]))
        self.assertEqual(summary["calendar"], (self.out / "calendar.ics").is_file())
        self.assertTrue((self.out / "kit.md").read_text(encoding="utf-8").strip())
        return kit["posts"]

    def test_batch_copy_stays_with_its_source_and_platform(self):
        screenplay = self.write_json("script.json", {"shots": [
            {"spoken": "Frame the lighthouse.", "visual": "Private camera notes"},
            {"spoken": "Wait for the beam."}]})
        custom = {platform: {"description": f"Waterfall tip for {platform}."} for platform in PLATFORMS}
        custom["youtube"]["title"] = "Silky water in camera"
        custom["hashtags"] = ["water", "shutter", "tripod", "film"]
        custom["keywords"] = ["slow shutter", "waterfall"]
        copy = self.write_json("copy.json", {"posts": [custom, {}]})
        posts = self.drafts("--script", self.script, "--script", screenplay, "--copy", copy,
                            "--approved-geotag", "Harbour", "--start", "2027-01-03T10:00",
                            "--timezone", "UTC", "--interval-days", "2", "--rotation", "1")
        calendar = (self.out / "calendar.ics").read_bytes()
        for day in ("03", "05"):
            self.assertEqual(calendar.count(f"DTSTART:202701{day}T100000Z".encode()), 3)
            group = [p["platform"] for p in posts if p["slot"]["utc"] == f"2027-01-{day}T10:00:00Z"]
            self.assertCountEqual(group, PLATFORMS)
        self.assertEqual(len(posts), 6)
        self.assertEqual(len({post["file"] for post in posts}), 6)
        for post in posts:
            platform = post["platform"]
            text = (self.out / post["file"]).read_text(encoding="utf-8")
            self.assertEqual(post["caption"], text.strip())
            self.assertNotIn("Private camera notes", text)
            self.assertEqual(post["geotag"], "Harbour" if platform == "instagram" else None)
            if post["slot"]["utc"].startswith("2027-01-05"):
                self.assertIn("Frame the lighthouse.", post["title"])
                self.assertIn("Wait for the beam.", post["description"])
                self.assertNotIn("Waterfall", text)
                continue
            self.assertEqual(post["description"], custom[platform]["description"])
            start = 1 + PLATFORMS.index(platform)
            tags = (custom["hashtags"] * 2)[start:start + 3]
            self.assertEqual(post["hashtags"], ["#" + tag for tag in tags])
            self.assertIn(" ".join(post["hashtags"]), text)
            self.assertIn("slow shutter", post["keywords"])
            if platform == "youtube":
                self.assertEqual(post["title"], custom["youtube"]["title"])

    def test_plan_produces_a_week_without_scheduling(self):
        week = self.root / "week"
        subprocess.run([sys.executable, "-B", SCRIPTS / "content_plan.py", "--niche", "Pottery",
                        "--start", "2027-01-03", "--out", week], capture_output=True, check=True, timeout=10)
        posts = self.drafts("--plan", week / "plan.json")
        self.assertCountEqual([p["platform"] for p in posts], PLATFORMS * 7)
        days = json.loads((week / "plan.json").read_bytes())["days"]
        self.assertCountEqual([p["title"] for p in posts if p["platform"] == "youtube"], [d["hook"] for d in days])
        self.assertFalse((self.out / "calendar.ics").exists())
        self.assertTrue(all(p["slot"] is None for p in posts))
        self.assertTrue(all(p["geotag"] is None for p in posts))

    def test_project_uses_visible_captions_only(self):
        clip = dict(kind="text", caption=True, at=0, duration=2, track=1, id="a", text="Снимаем закат с моста.")
        project = self.write_json("project.json", {"version": 2, "trackSettings": {"2": {"hidden": True}},
                                  "clips": [clip, dict(clip, id="b", track=2, text="Скрытый текст")]})
        posts = self.drafts("--project", project, "--language", "ru")
        self.assertCountEqual([p["platform"] for p in posts], PLATFORMS)
        for post in posts:
            self.assertIn("закат", post["caption"])
            self.assertNotIn("Скрытый", post["caption"])

    def test_reject_invalid_copy_before_writing(self):
        for records in ([], [{}, {}], [{"hashtags": ["one", "two"]}],
                        [{"hashtags": ["one", "two", "One"]}], [{"youtube": {"titel": "Typo"}}],
                        [{"instagram": {"description": "A" * 2200}}],
                        [{"tiktok": {"description": "🎥" * 1100}}],
                        [{"youtube": {"description": "Я" * 2500}}],
                        [{"instagram": {"description": "Inline #tag"}}]):
            with self.subTest(records=records):
                copy = self.write_json("copy.json", {"posts": records})
                result = self.cli("--script", self.script, "--copy", copy)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(self.out.exists())

    def test_calendar_gate_and_no_overwrite(self):
        opts = ("--script", self.script, "--timezone", "UTC", "--start", "2027-01-03T10:00")
        self.assertNotEqual(self.cli(*opts, "--not-before", "2027-01-04").returncode, 0)
        self.assertFalse(self.out.exists())
        self.drafts(*opts, "--not-before", "2027-01-03")
        original = (self.out / "kit.json").read_bytes()
        self.assertNotEqual(self.cli("--script", self.script).returncode, 0)
        self.assertEqual(original, (self.out / "kit.json").read_bytes())

    def test_script_takes_priority_over_unmatched_timeline(self):
        clip = dict(kind="text", caption=True, at=0, duration=2, track=1, text="Obsolete wording")
        project = self.write_json("edit.json", {"version": 2, "clips": [clip]})
        posts = self.drafts("--project", project, "--script", self.script)
        kit = json.loads((self.out / "kit.json").read_bytes())
        self.assertIs(kit["edit"]["matches_script"], False)
        self.assertTrue(all("waterfalls" in p["caption"] for p in posts))
        self.assertNotIn("Obsolete wording", str(kit))


if __name__ == "__main__":
    unittest.main()
