from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import trends


NOW = trends.seconds("2026-03-20T12:00:00Z")


def reel(code, age, views, handle="studio", caption=""):
    return dict(shortCode=code, ownerUsername=handle, type="Video",
                timestamp=trends.utc(NOW - age * trends.DAY), videoViewCount=views,
                caption=caption, url=f"https://www.instagram.com/p/{code}/?tracking=unwanted")


class Trends(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reel watchlist ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "private.sqlite3"
        self.db = trends.database(self.path)
        self.addCleanup(self.db.close)

    def cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            trends.main(["--db", str(self.path), *map(str, args)])
        return json.loads(buf.getvalue()) if buf.getvalue() else None

    def load(self, rows, observed=NOW):
        src = self.root / "export.json"
        src.write_text(json.dumps(rows))
        return trends.ingest(self.db, [src], observed)

    def picks(self, **args):
        return trends.recommend(self.db, NOW, **args)["recommendations"]

    def test_latest_insights_snapshot_and_older_import(self):
        src = self.root / "insights.json"
        src.write_text(json.dumps({"fetched_utc": trends.utc(NOW), "posts": [
            dict(url="https://www.instagram.com/reel/A/", type="reels", handle="studio",
                 timestamp="2026-03-18T12:00:00+0000", views=900.0, likes=0, comments=None),
            dict(reel("other", 1, 120), type="feed")]}))
        self.assertEqual(trends.ingest(self.db, [src])["added_snapshots"], 1)
        self.assertEqual(trends.ingest(self.db, [src])["skipped"]["duplicate snapshot"], 1)
        self.assertEqual(self.load([reel("A", 2, 600, caption="#Sketch")], NOW - 60)["reels"], 1)
        item, = self.picks()
        self.assertEqual((item["value"], item["topics"]), (900, ["sketch"]))
        self.assertNotIn("tracking", item["url"])
        self.assertEqual(self.picks(metric="engagement"), [])
        series = trends.history(self.db, "A")["snapshots"]
        self.assertEqual([x["views"] for x in series], [600, 900])
        self.assertEqual(series[1]["likes"], 0)
        self.assertIsNone(series[1]["engagement"])

    def test_relative_lift_freshness_and_creator_cap(self):
        self.load([reel("base" + str(i), 40 + i, 100) for i in range(3)] + [
            reel("fresh", 1, 500), reel("old", 26, 500), reel("third", 2, 200),
            reel("viral", 1, 5000, "big")])
        first, second = self.picks(per_handle=1)
        self.assertEqual((first["shortcode"], first["breakout"], first["baseline_count"]),
                         ("fresh", 5, 5))
        self.assertFalse(first["low_confidence"])
        self.assertTrue(second["low_confidence"])
        self.assertIsNone(second["breakout"])
        self.assertEqual([x["shortcode"] for x in self.picks(days=1)], ["fresh", "viral"])

    def test_interest_vote_and_reset(self):
        self.load([reel("A", 2, 120, "cook", "#food"),
                   reel("B", 2, 100, "draw", "#sketch"),
                   reel("C", 60, 100, "paint", "#Sketch")])
        self.assertEqual(self.picks()[0]["shortcode"], "A")
        trends.profile(self.db, ["#SKETCH"])
        self.assertEqual(self.picks()[0]["shortcode"], "B")
        trends.profile(self.db, [])
        trends.feedback(self.db, "C", "like")
        self.assertEqual(self.picks()[0]["shortcode"], "B")
        trends.feedback(self.db, "B", "hide")
        self.assertEqual(len(self.picks()), 1)
        trends.feedback(self.db, "B", "clear")
        self.assertEqual(len(self.picks()), 2)
        with self.assertRaises(ValueError):
            trends.feedback(self.db, "unknown", "like")

    def test_native_fields_and_zero_baseline(self):
        rows = [reel(str(i), 5 + i, 0) for i in range(3)]
        rows.append(dict(username="studio", permalink="https://instagram.com/reel/AA/",
                         media_product_type="REELS", timestamp="2026-03-19T13:00:00.1Z",
                         like_count=12, comments_count=1, video_view_count=555))
        self.load({"items": rows})
        picked, = self.picks()
        self.assertEqual(picked["handle_median"], 0)
        self.assertTrue(picked["low_confidence"])
        self.assertIsNone(picked["breakout"])
        self.assertEqual(self.picks(metric="engagement")[0]["value"], 13)

    def test_reject_bad_exports(self):
        report = self.load([dict(reel("A", 1, 100), url="https://example.com/p/A/"),
                            reel("B", 2, -2), reel("C", -1, 100), None, reel("D", 1, "1k")])
        self.assertEqual(sum(report["skipped"].values()), 5)
        self.assertEqual(self.picks(), [])

    def test_cli_and_safe_html(self):
        src, out, page = (self.root / name for name in ("data file.csv", "out.json", "results.html"))
        now = time.time()
        src.write_text("handle,url,timestamp,likes,comments,caption\n"
                       f"draw,https://instagram.com/reel/C01/,{trends.utc(now - 3600)},12,6,<script>x</script>\n")
        self.cli("ingest", src, "--observed", trends.utc(now))
        self.cli("prefer", "@draw")
        self.cli("recommend", "--metric", "engagement", "--out", out, "--html", page)
        item, = json.loads(out.read_text())["recommendations"]
        self.assertEqual(item["value"], 18)
        self.assertIn("&lt;script&gt;", page.read_text())
        self.assertNotIn("<script>", page.read_text())
        self.cli("feedback", item["shortcode"], "like")
        self.assertEqual(self.cli("recommend", "--metric", "engagement")["candidates"], 0)
        with self.assertRaises(SystemExit):
            self.cli("recommend", "--out", out)

    @patch.object(trends.subprocess, "run")
    def test_preview_budget_and_single_refresh(self, run):
        self.assertTrue(self.cli("refresh", "insights", "123")["preview"])
        run.assert_not_called()
        self.assertTrue(self.cli("refresh", "apify", "@studio")["preview"])
        self.assertNotIn("--execute", run.call_args.args[0])
        run.reset_mock()
        save = self.root / "latest.json"
        args = ("refresh", "apify", "@studio", "--execute", "--save", save)
        for extra in ([], ["--max-usd", "0"], ["--max-usd", "nan"]):
            with self.assertRaises(SystemExit):
                self.cli(*args, *extra)
        run.assert_not_called()

        def mock_export(command, **kwargs):
            self.assertIn("--execute", command)
            self.assertEqual(command[command.index("--max-usd") + 1], "0.12")
            save.write_text(json.dumps([dict(reel("A", 2, 123), timestamp=trends.utc(time.time() - 10))]))

        run.side_effect = mock_export
        self.assertEqual(self.cli(*args, "--max-usd", "0.12")["added_snapshots"], 1)
        with self.assertRaises(SystemExit):
            self.cli(*args, "--max-usd", "0.12")
        run.assert_called_once()
