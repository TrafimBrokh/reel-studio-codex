from argparse import Namespace
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import tiktok_stats


@patch("tiktok_stats.http.client.HTTPSConnection")
class TikTokStats(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_preview_and_validation(self, connection):
        args = Namespace(ids=["101", "101"], fetch=False, out=None)
        self.assertEqual(tiktok_stats.report(args), {"dryRun": True, "videoIds": ["101"]})
        args.fetch = True
        with self.assertRaisesRegex(ValueError, "REEL_TIKTOK_TOKEN"):
            tiktok_stats.report(args)
        for args.ids in (["bad"], ["01"], [], list(map(str, range(1, 22)))):
            with self.assertRaisesRegex(ValueError, "numeric"):
                tiktok_stats.report(args)
        connection.assert_not_called()

    @patch.dict(os.environ, REEL_TIKTOK_TOKEN="example")
    def test_counts_and_request(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        videos = [{"id": "101", "view_count": 0, "like_count": 0, "share_count": 0, "comment_count": 0},
                  {"id": "102", "view_count": 100, "like_count": 5, "comment_count": 3, "share_count": 1},
                  {"id": "103", "view_count": 10, "like_count": 0, "comment_count": 1}]
        response.read.return_value = json.dumps({"error": {"code": "ok"}, "data": {"videos": videos}})
        with tempfile.TemporaryDirectory() as tmp:
            args = Namespace(ids=["101", "102", "103", "104"], fetch=True,
                             out=Path(tmp)/"new dir"/"video stats.json")
            data = tiktok_stats.report(args)
            self.assertEqual(json.loads(args.out.read_text()), data)
            self.assertEqual(data["missingIds"], ["104"])
            self.assertEqual([r["interactionsPer100Views"] for r in data["videos"]], [9, None, None])
            self.assertIsNone(data["videos"][1]["shares"])
            self.assertEqual(data["videos"][2]["views"], 0)
            with self.assertRaisesRegex(ValueError, "fresh"):
                tiktok_stats.report(args)
        connection.assert_called_once_with("open.tiktokapis.com", timeout=40)
        method, url, body, headers = connection.return_value.request.call_args.args
        self.assertEqual(method, "POST")
        self.assertEqual(url, "/v2/video/query/?fields=id,view_count,like_count,comment_count,share_count")
        self.assertEqual(json.loads(body), {"filters": {"video_ids": args.ids}})
        self.assertEqual(headers["Authorization"], "Bearer example")
        connection.return_value.close.assert_called_once()

    @patch.dict(os.environ, REEL_TIKTOK_TOKEN="example")
    def test_failures_do_not_echo_responses(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        for body in ({"error": {"code": "example"}}, {"example": []},
                     {"error": {"code": "ok"}, "data": {"videos": [{"id": "example"}]}},
                     {"error": {"code": "ok"}, "data": {"videos": [{"id": "101", "like_count": -1}]}}):
            response.read.return_value = json.dumps(body)
            with self.assertRaises(ValueError) as error:
                tiktok_stats.report(Namespace(ids=["101"], fetch=True, out=None))
            self.assertNotIn("example", str(error.exception))
