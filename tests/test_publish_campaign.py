"""Offline campaign checks through the installed publish-kit CLI."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from publish_calendar import calendar_text, slots
import publish_kit

PLATFORMS = ("instagram", "tiktok", "youtube")
TAGS = ["Tide", "Shore", "Waves", "Sea", "Coast", "Surf"]


class PublishCampaign(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="launch drafts ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "private kit"
        self.script = self.root / "speech.txt"
        self.script.write_text("Tide pools near the beach.\nCheck the waves before heading out.",
                               encoding="utf-8")

    def command(self, *args, copy=None):
        command = [SCRIPTS / "publish_kit.py", "--script", self.script, "--out", self.out, *args]
        if copy is not None:
            path = self.root / "copy.json"
            path.write_text(json.dumps({"posts": copy}, ensure_ascii=False), encoding="utf-8")
            command.extend(["--copy", path])
        return list(map(str, command))

    def build(self, *args, **kwargs):
        command = [sys.executable, "-B", *self.command(*args, **kwargs)]
        result = subprocess.run(command, cwd=self.root, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        kit = json.loads((self.out / "kit.json").read_bytes())
        self.assertIs(summary["published"], False)
        self.assertIs(kit["published"], False)
        self.assertEqual(kit["status"], "draft")
        self.assertEqual(summary["drafts"], len(kit["posts"]))
        self.assertEqual(summary["calendar"], (self.out / "calendar.ics").exists())
        return kit

    def reject(self, *args, **kwargs):
        # Exercise the CLI parser in process for the validation matrix.
        with patch.object(sys, "argv", self.command(*args, **kwargs)), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                publish_kit.main()
        self.assertEqual(caught.exception.code, 2)
        self.assertFalse(self.out.exists())

    def test_batch_overrides_and_local_launch_day(self):
        second = self.root / "second.txt"
        second.write_text("Tide pool route.\nStart at the lighthouse.", encoding="utf-8")
        copy = [
            dict(phase="prelaunch", market="East", approved_geotag=None, cta_keyword="MAP", tag_count=5),
            {},
        ]
        for record, phrase in zip(copy, ("Preview the map", "Read the guide")):
            record.update(hashtags=TAGS, keywords=["Tide"])
            for platform in PLATFORMS:
                record[platform] = {"description": f"Tide pools on {platform}. {phrase}."}
        copy[0]["tiktok"]["tag_count"] = 3
        kit = self.build("--script", second, "--phase", "launch", "--market", "West",
                         "--approved-geotag", "Stone Pier", "--cta-keyword", "GUIDE", "--tag-count", "4",
                         "--rotation", "2", "--launch-date", "2027-01-03", "--start", "2027-01-02T00:15",
                         "--timezone", "Asia/Kathmandu", copy=copy)
        self.assertEqual(kit["review"]["launch_date"], "2027-01-03")
        self.assertIs(kit["review"]["ready_for_review"], True, kit["review"])
        listing = (self.out / "publications.md").read_text(encoding="utf-8")
        self.assertCountEqual([p["id"] for p in kit["posts"]],
                              [f"{i:02d}-{platform}" for i in (1, 2) for platform in PLATFORMS])
        for post in kit["posts"]:
            index = int(post["id"][:2]) - 1
            platform = post["platform"]
            self.assertEqual(post["phase"], ("prelaunch", "launch")[index])
            self.assertEqual(post["market"], ("East", "West")[index])
            self.assertEqual(post["cta_keyword"], ("MAP", "GUIDE")[index])
            self.assertEqual(post["geotag"], "Stone Pier" if index == 1 and platform == "instagram" else None)
            self.assertEqual(post["description"], copy[index][platform]["description"])
            start = 2 + index + PLATFORMS.index(platform)
            count = 4 if index else (3 if platform == "tiktok" else 5)
            self.assertEqual(post["hashtags"], ["#" + tag for tag in (TAGS * 2)[start:start + count]])
            text = (self.out / post["file"]).read_text(encoding="utf-8").strip()
            self.assertEqual(text, post["description"] + "\n\n" + " ".join(post["hashtags"]))
            self.assertIn(post["file"], listing)
        # Both local slots are on the previous UTC day.
        calendar = (self.out / "calendar.ics").read_bytes()
        for day in ("01", "02"):
            self.assertEqual(calendar.count(f"DTSTART:202701{day}T183000Z".encode()), 3)
        self.assertNotIn(b"Stone Pier", calendar)

    def test_repeated_tag_sets_are_checked_per_platform(self):
        first = {"hashtags": TAGS[:3]}
        second = {"hashtags": TAGS[3:], "instagram": {"hashtags": ["shore", "WAVES", "tide"]}}
        kit = self.build("--script", self.script, copy=[first, second])
        issues = kit["review"]["issues"]
        repeats = {ident for ident, flags in issues.items() if "repeated_tags" in flags}
        self.assertEqual(repeats, {"01-instagram", "02-instagram"})

    def test_private_metadata_is_inert_in_review_sheets(self):
        marker = "![note](local.png)"
        kit = self.build("--market", marker, "--start", "2027-01-02T18:00", "--timezone", "UTC")
        for sheet in ("publications.md", "kit.md"):
            lines = (self.out / sheet).read_text(encoding="utf-8").splitlines()
            matching = [line for line in lines if marker in line]
            self.assertTrue(matching)
            self.assertTrue(all(line.startswith("    ") for line in matching))
        self.assertNotIn(marker.encode(), (self.out / "calendar.ics").read_bytes())
        for post in kit["posts"]:
            self.assertNotIn(marker, post["caption"])

    def test_unresolved_launch_and_duplicate_copy_are_reported_without_rewriting(self):
        custom = {"instagram": {"description": "Check the coastline."},
                  "tiktok": {"description": "CHECK  the\ncoastline."},
                  "youtube": {"description": "Walk along the Coast!"}}
        kit = self.build("--phase", "prelaunch", "--cta-keyword", "COAST", copy=[custom])
        self.assertFalse((self.out / "calendar.ics").exists())
        self.assertIs(kit["review"]["ready_for_review"], False)
        for post in kit["posts"]:
            issues = kit["review"]["issues"][post["id"]]
            self.assertIn("launch_date_missing", issues)
            self.assertEqual(post["description"], custom[post["platform"]]["description"])
            for code in ("duplicate_description", "cta_keyword_missing"):
                self.assertEqual(code in issues, post["platform"] != "youtube", issues)

    def test_russian_defaults_and_missing_slots(self):
        self.script.write_text("Снимаем волны на рассвете.\nБерём штатив и длинный объектив.", encoding="utf-8")
        kit = self.build("--phase", "launch", "--launch-date", "2027-01-03", "--cta-keyword", "ПЛАН")
        self.assertEqual(kit["language"], "ru")
        self.assertFalse((self.out / "calendar.ics").exists())
        self.assertEqual(len({p["description"] for p in kit["posts"]}), 3)
        for post in kit["posts"]:
            issues = kit["review"]["issues"][post["id"]]
            self.assertIn("slot_missing", issues)
            self.assertNotIn("cta_keyword_missing", issues)
            self.assertIn("ПЛАН", post["description"].upper())
            self.assertIsNone(post["slot"])

    def test_keywords_require_whole_words_and_preserve_the_spoken_cta(self):
        self.script = self.root / "story.json"
        close = "Which shot would you choose?"
        lines = ["A cart enters the studio.", "Watch the back wheel.", close]
        self.script.write_text(json.dumps({"keyword": "art", "cta": close,
                                           "shots": [{"spoken": line} for line in lines]}), encoding="utf-8")
        kit = self.build(copy=[{"tiktok": {"keywords": ["art"]},
                                "youtube": {"title": "Café lighting", "keywords": ["CAFE\u0301 lighting"]}}])
        posts = {p["platform"]: p for p in kit["posts"]}
        self.assertNotIn("art", posts["instagram"]["keywords"])
        self.assertNotIn("#art", posts["instagram"]["hashtags"])
        self.assertIs(posts["tiktok"]["primary_in_opening"], False)
        self.assertIs(posts["youtube"]["primary_in_opening"], True)
        for post in kit["posts"]:
            self.assertEqual(post["description"].count(close), 1)

    def test_batch_keeps_distinct_details_and_replaces_the_old_cta(self):
        other = self.root / "other.txt"
        for script, detail in ((self.script, "Lighthouse"), (other, "Harbour")):
            script.write_text(f"Tide.\nWaves.\n{detail}.\nComment LEGACY.", encoding="utf-8")
        kit = self.build("--script", other, "--cta-keyword", "MAP", "--tag-count", "5")
        for post in kit["posts"]:
            detail = "Lighthouse" if post["id"].startswith("01-") else "Harbour"
            self.assertIn(detail, post["description"])
            self.assertEqual(post["description"].count("MAP"), 1)
            self.assertNotIn("legacy", post["caption"].casefold())
            self.assertNotIn("legacy", post["keywords"])
            self.assertIn("tag_count", kit["review"]["issues"][post["id"]])

    def test_sparse_legacy_script_stays_a_draft(self):
        self.script.write_text("Tide.", encoding="utf-8")
        kit = self.build()
        self.assertCountEqual([p["platform"] for p in kit["posts"]], PLATFORMS)
        self.assertIsNone(kit["review"]["launch_date"])
        for post in kit["posts"]:
            self.assertIsNone(post["geotag"])
            self.assertIsNone(post["slot"])
            self.assertEqual(post["hashtags"], ["#tide"])
            issues = kit["review"]["issues"][post["id"]]
            self.assertIn("tag_count", issues)
            self.assertNotIn("launch_date_missing", issues)

    def test_gate_checks_every_source_before_writing(self):
        opts = ("--start", "2027-01-02T18:00", "--timezone", "UTC", "--launch-date", "2027-01-03")
        for extra in ((), ("--phase", "launch"), ("--phase", "evergreen"),
                      ("--phase", "prelaunch", "--script", self.script)):
            with self.subTest(extra=extra):
                self.reject(*opts, *extra)

    def test_bad_campaign_metadata_and_insufficient_custom_pools(self):
        for key, value in (("phase", "ready"), ("market", "A\nB"), ("cta_keyword", "one two"),
                           ("cta_keyword", "123"), ("tag_count", 2), ("tag_count", 6)):
            with self.subTest(key=key, value=value):
                self.reject("--" + key.replace("_", "-"), str(value))
                self.reject(copy=[{key: value}])
        for record in ({"tag_count": True}, {"approved_geotag": False}, {"market": "\u200d"},
                       {"tag_count": 5, "hashtags": TAGS[:4]},
                       {"hashtags": TAGS[:3], "youtube": {"tag_count": 4}}):
            with self.subTest(record=record):
                self.reject(copy=[record])
        for date in ("2027-02-29", "2027-01-03T10:00", "20270103"):
            with self.subTest(date=date):
                self.reject("--launch-date", date)

    def test_calendar_replay_requires_a_valid_utc_stamp(self):
        slot = slots("2027-01-01T10:00", "UTC", 1, 1)[0]
        posts = [dict(id="01", title="Tide", platform="youtube", slot=slot)]
        stamp = "20261231T143512Z"
        calendar = calendar_text(posts, stamp=stamp)
        self.assertIn("\r\nDTSTAMP:" + stamp + "\r\n", calendar)
        self.assertEqual(calendar_text(posts, stamp=stamp), calendar)
        for bad in ("20270229T143512Z", stamp[:-1], stamp + "\r\nMETHOD:REQUEST", ""):
            with self.subTest(stamp=bad), self.assertRaises(ValueError):
                calendar_text(posts, stamp=bad)


if __name__ == "__main__":
    unittest.main()
