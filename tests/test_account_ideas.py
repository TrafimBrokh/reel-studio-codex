import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import account_ideas as ai


def posts(owner="demo", audience=500, counts=(100, 80, 20, 10, 0)):
    return [dict(handle=owner, id=owner + str(i), views=n, followers=audience,
                 caption="3 pours? #espresso" if i < 2 else "Morning #tea",
                 url=f"https://instagram.com/reel/{owner}{i}/?tracking=private")
            for i, n in enumerate(counts)]


class AccountIdeas(unittest.TestCase):
    def test_patterns_and_peer_comparisons(self):
        similar = posts("similar", 600, [110, 90, 12])
        similar[-1]["caption"] = "#ceramics"
        rows = posts() + similar + posts("huge", 12000)
        rows += [dict(rows[0], id="new", views=10000), dict(handle="demo", id="hidden", views=-1),
                 dict(rows[0], url="https://invalid.example/reel/abc/")]
        report = ai.analyze(rows, "demo", language="ru")
        self.assertEqual((report["median"], report["count"], report["above_median"]), (20, 5, 2))
        self.assertEqual(report["skipped"]["duplicate"], 1)
        self.assertEqual(len(report["comparisons"]), 1)
        peer = report["comparisons"][0]
        self.assertEqual(peer["handle"], "similar")
        self.assertEqual((peer["my_median"], peer["peer_median"]), (90, 100))
        self.assertTrue(peer["size_checked"])
        topic = next(p for p in report["patterns"] if p["feature"] == "topic")
        self.assertEqual((topic["label"], topic["above_median"], topic["total"]), ("espresso", 2, 2))
        self.assertEqual(len({p["hook"] for p in report["ideas"]}), 3)
        for idea in report["ideas"]:
            self.assertIn("espresso", idea["hook"])
            self.assertIn("медиана 20", idea["why"])
            self.assertEqual(len(idea["steps"]), 3)
            self.assertEqual([p["handle"] for p in idea["examples"]], ["demo", "similar"])
            self.assertTrue(idea["examples"][0]["url"].startswith("https://www.instagram.com/reel/"))
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual([p["value"] for p in report["recommendations"]], [100, 80])
        self.assertFalse(report["recommendations"][0]["low_confidence"])

    def test_unknown_counts_and_ties(self):
        rows = [dict(id=str(n), username="demo", like_count=5, comments_count=0) for n in range(3)]
        rows.append(dict(id="hidden", username="demo", like_count=20))
        report = ai.analyze(rows, "demo", metric="engagement")
        self.assertEqual((report["count"], report["median"]), (3, 5))
        self.assertTrue(report["low_confidence"])
        self.assertFalse(report["patterns"] or report["recommendations"])
        self.assertTrue(all(not p["above_median"] and not p["examples"][0]["url"] for p in report["ideas"]))
        with self.assertRaises(ValueError):
            ai.analyze(rows, "demo")
        with self.assertRaises(ValueError):
            ai.analyze(posts(), "other")
        zero = ai.analyze(posts(counts=[10, 0, 0]), "demo")
        self.assertIsNone(zero["recommendations"][0]["breakout"])

    @patch.object(ai, "request")
    def test_offline_csv_and_json(self, request):
        with tempfile.TemporaryDirectory() as root:
            data = Path(root) / "my posts.csv"
            data.write_text("username,shortcode,type,views,caption\ndemo,abc,reel,100,#tea\n")
            other = Path(root) / "other.json"
            other.write_text(json.dumps({"posts": posts("peer") + posts()}))
            out = Path(root) / "reports" / "new ideas.json"
            command = ["@DEMO", "--from-file", str(data), "--compare", str(other), "--out", str(out)]
            with patch("sys.stdout", new=io.StringIO()):
                ai.main(command)
            report = json.loads(out.read_text())
            self.assertEqual(report["count"], 1)
            self.assertEqual(report["ideas"][0]["examples"][0]["url"], "https://www.instagram.com/reel/abc/")
            self.assertEqual(out.stat().st_mode & 0o077, 0)
            with patch("sys.stderr", new=io.StringIO()), self.assertRaises(SystemExit):
                ai.main(["@demo", "--fetch", "--out", str(out)])
        request.assert_not_called()

    def test_tiktok_import_does_not_mix_platforms(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "authorized.json"
            source.write_text(json.dumps(dict(handle="demo", platform="tiktok", data={"videos": [
                dict(id="1234", view_count=15, video_description="#piano", create_time=12345)]})))
            rows = ai.load(source) + posts()
            report = ai.analyze(rows, "demo", platform="tiktok")
            self.assertEqual(report["count"], 1)
            self.assertEqual(report["posts"][0]["url"], "https://www.tiktok.com/@demo/video/1234")

    @patch.object(ai, "request")
    def test_fetch_scopes_media_to_owner(self, request):
        request.side_effect = [
            {"data": [{"instagram_business_account": {"id": "42", "username": "Demo"}}],
             "paging": {"next": "https://invalid.example"}},
            {"data": [{"id": "11", "username": "demo", "media_product_type": "REELS", "caption": "#tea"},
                      {"id": "12", "username": "other", "media_product_type": "REELS"}]},
            {"data": [{"name": "views", "values": [{"value": 500}]}]}]
        rows = ai.fetch("demo", None, 5, "views")
        self.assertEqual(ai.analyze(rows, "demo")["median"], 500)
        self.assertEqual(request.call_count, 3)
        self.assertTrue(request.call_args_list[0].args[0].startswith("me/accounts?"))
        self.assertTrue(request.call_args_list[1].args[0].startswith("42/media?"))
        self.assertEqual(request.call_args_list[2].args[0], "11/insights?period=lifetime&metric=views")
        self.assertTrue(all(c.kwargs == {"user": True} for c in request.call_args_list))

    @patch.object(ai, "request")
    def test_mismatched_account_stops_before_media(self, request):
        request.return_value = {"id": "42", "username": "other"}
        with self.assertRaisesRegex(ValueError, "match"):
            ai.fetch("demo", "42", 20, "likes")
        with self.assertRaises(ValueError):
            ai.fetch("demo", "42?fields=other", 20, "views")
        request.assert_called_once()
