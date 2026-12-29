import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import youtube_analytics as analytics
import youtube_api as yt
import youtube_stats as stats


def response(payload):
    return Mock(status=200, read=Mock(return_value=json.dumps(payload).encode()))


def table(columns, *rows):
    return response({"columnHeaders": [{"name": key} for key in columns], "rows": rows})


@patch.dict(os.environ, {"YOUTUBE_ACCESS_TOKEN": "fixture"})
@patch("youtube_api.http.client.HTTPSConnection")
class Analytics(unittest.TestCase):
    def setUp(self):
        self.key = "abcdefghijk"
        self.args = SimpleNamespace(ids=[self.key, "12345678901"], analytics=True,
                                    start="2026-03-01", end="2026-03-31", out=None, fetch=True)
        self.videos = {"items": [{"id": self.key, "statistics": {"viewCount": "999"}}]}

    def test_preview_and_dates(self, https):
        self.args.fetch = False
        self.assertEqual(stats.report(self.args)["maxAnalyticsRequests"], 4)
        for start in ("2026-03-32", "2026-04-01", None, "20260304"):
            self.args.start = start
            with self.assertRaises(ValueError):
                stats.report(self.args)
        self.args.analytics = False
        with self.assertRaisesRegex(ValueError, "Dates"):
            stats.report(self.args)
        https.assert_not_called()

    def test_queries_and_private_report(self, https):
        client = https.return_value
        client.getresponse.side_effect = [
            response(self.videos),
            table(reversed(analytics.WATCH), [68.2, 20, 0, 3]),
            table([analytics.POSITION, *analytics.CURVE], [1, .2, None], [.01, 1.3, .7])]
        with tempfile.TemporaryDirectory() as folder:
            self.args.out = Path(folder) / "watch time.json"
            result = stats.report(self.args)
            self.assertEqual(json.loads(self.args.out.read_text()), result)
            self.assertEqual(self.args.out.stat().st_mode & 0o077, 0)
        self.assertEqual(result["missingIds"], ["12345678901"])
        video = result["videos"][0]
        self.assertEqual(video["views"], 999)
        info = video["analytics"]
        self.assertEqual([info[k] for k in analytics.WATCH], [3, 0, 20, 68.2])
        self.assertEqual([r["audienceWatchRatio"] for r in info["retention"]], [1.3, .2])
        self.assertEqual(https.call_count, 3)
        for i in (1, 2):
            self.assertEqual(https.call_args_list[i].args[0], "youtubeanalytics.googleapis.com")
            call = client.request.call_args_list[i]
            method, path = call.args
            body, headers = call.kwargs["body"], call.kwargs["headers"]
            self.assertEqual((method, urlsplit(path).path, body), ("GET", "/v2/reports", None))
            self.assertEqual(headers["Authorization"], "Bearer fixture")
            self.assertNotIn("fixture", path)
            query = parse_qs(urlsplit(path).query)
            self.assertEqual(query["ids"], ["channel==MINE"])
            self.assertEqual(query["filters"], ["video==" + self.key])
            self.assertEqual(query["startDate"], [self.args.start])
            self.assertEqual(query["endDate"], [self.args.end])
            self.assertEqual(query.get("dimensions"), [analytics.POSITION] if i == 2 else None)

    def test_missing_and_failure(self, https):
        client = https.return_value
        client.getresponse.side_effect = [
            response(self.videos), table(analytics.WATCH), table([analytics.POSITION, *analytics.CURVE]),
            response(self.videos), table(analytics.WATCH), table([analytics.POSITION, *analytics.CURVE],
                                                                [1.5, 0, 0]),
            response(self.videos), Mock(status=403)]
        data = stats.report(self.args)["videos"][0]["analytics"]
        self.assertIsNone(data["estimatedMinutesWatched"])
        self.assertEqual(data["retention"], [])
        with tempfile.TemporaryDirectory() as folder:
            self.args.out = Path(folder) / "failed.json"
            for reason in ("position", "403"):
                with self.assertRaisesRegex(ValueError, reason):
                    stats.report(self.args)
                self.assertFalse(self.args.out.exists())

    def test_analytics_endpoint_is_read_only(self, https):
        url = "https://youtubeanalytics.googleapis.com/v2/reports"
        for method, target in [("POST", url), ("PUT", url), ("GET", url + "/extra"),
                               ("GET", url.replace(".com", ".com.example"))]:
            with self.assertRaisesRegex(ValueError, "endpoint"):
                yt.request(method, target)
        https.assert_not_called()
