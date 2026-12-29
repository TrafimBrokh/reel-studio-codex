import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import instagram as ig

VIDEO = "https://cdn.example.org/clip.mp4?signature=never-print"


class Reels(unittest.TestCase):
    @patch.object(ig, "request")
    def test_preview_offline_and_confirmation(self, send):
        with patch("sys.stdout", new_callable=io.StringIO) as stdout:
            ig.main(["--account", "123", "--video-url", VIDEO, "--caption", "Hi"])
            self.assertTrue(json.loads(stdout.getvalue())["dry_run"])
            self.assertNotIn("never-print", stdout.getvalue())
        for video, confirm in [(VIDEO, "777"), ("http://host.com/a", "123"),
                               ("https://127.0.0.1/test", "123"), ("https://a@host.com/a", "123")]:
            with self.assertRaises(ValueError):
                ig.submit("123", video, confirm=confirm)
        send.assert_not_called()

    @patch.object(ig.time, "sleep")
    @patch.dict(os.environ, {"REEL_IG_PAGE_TOKEN": "fixture", "REEL_META_VERSION": "v24.0"})
    @patch.object(ig.http.client, "HTTPSConnection")
    def test_create_poll_then_publish(self, client, delay):
        connection = client.return_value
        replies = [{"id": "456"}, {"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}, {"id": "789"}]
        connection.getresponse.side_effect = [
            Mock(status=200, read=Mock(return_value=json.dumps(r).encode())) for r in replies]
        self.assertEqual(ig.submit("123", VIDEO, "Снег", True, "123")["media_id"], "789")
        calls = connection.request.call_args_list
        self.assertEqual([c.args[0] for c in calls], ["POST", "GET", "GET", "POST"])
        self.assertEqual(calls[0].args[1], "/v24.0/123/media")
        self.assertEqual(parse_qs(calls[0].args[2].decode())["caption"], ["Снег"])
        self.assertEqual(calls[-1].args[1], "/v24.0/123/media_publish")
        self.assertEqual(calls[-1].args[2], b"creation_id=456")
        self.assertEqual(calls[0].args[3]["Authorization"], "Bearer fixture")
        delay.assert_called_once_with(60)

    @patch.object(ig.time, "sleep")
    @patch.object(ig, "request")
    def test_no_blind_retry(self, send, delay):
        for state in ("ERROR", "EXPIRED", "IN_PROGRESS", "PUBLISHED"):
            send.reset_mock()
            send.side_effect = [{"id": "456"}] + [{"status_code": state}] * 6
            if state == "PUBLISHED":
                self.assertEqual(ig.submit("123", VIDEO, confirm="123")["status"], state)
            else:
                with self.assertRaises(ValueError):
                    ig.submit("123", VIDEO, confirm="123")
            self.assertFalse(any("/media_publish" in c.args[0] for c in send.call_args_list))
