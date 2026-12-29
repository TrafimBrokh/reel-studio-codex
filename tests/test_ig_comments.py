import os
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import ig_comments as comments
import instagram


class Comments(unittest.TestCase):
    @patch.object(comments, "request")
    def test_pagination_never_follows_links(self, send):
        send.side_effect = [
            {"data": [{"id": "42", "text": "Hi"}],
             "paging": {"next": "https://example.com/private", "cursors": {"after": "a&b"}}},
            {"data": [{"id": "42"}, {"id": "43"}]}]
        out = comments.listing("123", pages=2)
        self.assertEqual(len(out["comments"]), 2)
        self.assertFalse(out["has_more"])
        self.assertNotIn("private", str(out))
        path = send.call_args_list[1].args[0]
        self.assertTrue(path.startswith("123/comments?"))
        self.assertIn("after=a%26b", path)

    @patch.object(comments, "request")
    def test_offline_preview_and_mismatched_target(self, send):
        for mode, msg in (("reply", "Welcome"), ("hide", None), ("show", None)):
            self.assertTrue(comments.action(mode, "123", "42", msg)["dry_run"])
            with self.assertRaises(ValueError):
                comments.action(mode, "123", "42", msg, "999")
        send.assert_not_called()
        send.return_value = {"id": "42", "media": {"id": "999"}}
        with self.assertRaises(ValueError):
            comments.action("hide", "123", "42", confirm="42")
        send.assert_called_once()

    @patch.dict(os.environ, {"REEL_IG_USER_TOKEN": "fixture", "REEL_META_VERSION": "v24.0"})
    @patch.object(instagram.http.client, "HTTPSConnection")
    def test_one_reply(self, client):
        conn = client.return_value
        replies = [{"id": "42", "media": {"id": "123"}}, {"id": "77"}]
        conn.getresponse.side_effect = [
            Mock(status=200, read=Mock(return_value=json.dumps(r).encode())) for r in replies]
        out = comments.action("reply", "123", "42", "Спасибо!", "42")
        self.assertEqual(out["reply_id"], "77")
        calls = conn.request.call_args_list
        self.assertEqual([c.args[0] for c in calls], ["GET", "POST"])
        self.assertEqual(calls[1].args[1], "/v24.0/42/replies")
        self.assertEqual(parse_qs(calls[1].args[2].decode()), {"message": ["Спасибо!"]})

    @patch.object(comments, "request")
    def test_visibility(self, send):
        current = {"id": "42", "media": {"id": "123"}, "hidden": False}
        send.side_effect = [current, current, {"success": True}, current, {"success": False}]
        self.assertFalse(comments.action("show", "123", "42", confirm="42")["changed"])
        self.assertTrue(comments.action("hide", "123", "42", confirm="42")["changed"])
        send.assert_called_with("42", {"hide": "true"}, user=True)
        with self.assertRaises(ValueError):
            comments.action("hide", "123", "42", confirm="42")
        self.assertEqual(send.call_count, 5)
