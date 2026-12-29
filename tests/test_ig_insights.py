import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import ig_insights as insights
import instagram


class Insights(unittest.TestCase):
    @patch.dict(os.environ, {"REEL_IG_PAGE_TOKEN": "unused", "REEL_IG_USER_TOKEN": "fixture",
                             "REEL_META_VERSION": "v24.0"})
    @patch.object(instagram.http.client, "HTTPSConnection")
    def test_scoped_report(self, client):
        conn = client.return_value
        replies = [
            {"id": "123", "media_product_type": "REELS", "username": "creator"},
            {"data": [{"name": "views", "values": [{"value": 112}]},
                      {"name": "total_interactions", "total_value": {"value": 11}},
                      {"name": "reach", "values": [{"value": 100}]},
                      {"name": "saved", "values": [{"value": 0}]}]},
            {"id": "456", "media_product_type": "FEED"}, {"data": []}]
        conn.getresponse.side_effect = [
            Mock(status=200, read=Mock(return_value=json.dumps(r).encode())) for r in replies]
        reel, post = insights.report(["123", "456", "123"])["posts"]
        self.assertEqual((reel["views"], reel["saved"], reel["interactions_per_100_reached"]), (112, 0, 11))
        self.assertIn("comments", reel["missing_metrics"])
        self.assertIsNone(post["interactions_per_100_reached"])
        calls = conn.request.call_args_list
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(c.args[0] == "GET" and c.args[3]["Authorization"] == "Bearer fixture"
                            and "fixture" not in c.args[1] for c in calls))
        self.assertIn("/123/insights?", calls[1].args[1])
        self.assertIn("ig_reels_avg_watch_time", calls[1].args[1])
        self.assertNotIn("ig_reels_avg_watch_time", calls[3].args[1])

    @patch.object(insights, "request")
    def test_reject_bad_id_before_request(self, send):
        with self.assertRaises(ValueError):
            insights.report(["111", "222?fields=other"])
        send.assert_not_called()
        send.return_value = {"id": "111", "media_product_type": "STORY"}
        with self.assertRaises(ValueError):
            insights.report(["111"])
        send.assert_called_once()

    def test_unavailable_values(self):
        for row in ({"values": [{"value": 4}, {"value": 5}]},
                    {"period": "day", "values": [{"value": 1}]},
                    {"total_value": {"value": False}}, {"values": []}):
            self.assertIsNone(insights.lifetime(row))
