import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import tiktok as tt

URL = "https://open-upload.tiktokapis.com/video/?upload_id=abc&upload_token=fixture"


class TikTok(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "my test.mp4"
        self.file.write_bytes(b"fixture")
        meta = patch.object(tt, "media_info", return_value={"duration": 3, "width": 720, "height": 1280})
        meta.start()
        self.addCleanup(meta.stop)

    @patch.object(tt, "api")
    def test_preview_and_wrong_account(self, api):
        self.assertTrue(tt.draft(self.file)["dry_run"])
        api.assert_not_called()
        api.return_value = {"user": {"open_id": "test"}}
        with self.assertRaises(ValueError):
            tt.draft(self.file, "someone-else")
        self.assertEqual(api.call_count, 1)

    @patch.object(tt, "transfer")
    @patch.object(tt, "api")
    def test_inbox_only(self, api, transfer):
        api.side_effect = [{"user": {"open_id": "fixture"}}, {"publish_id": "v_inbox~123", "upload_url": URL},
                           {"status": "SEND_TO_USER_INBOX"}]
        result = tt.draft(self.file, "fixture")
        self.assertEqual(result["status"], "SEND_TO_USER_INBOX")
        self.assertEqual(api.call_args_list[1].args[0], "inbox/video/init/")
        self.assertEqual(transfer.call_args.args[3]["video_size"], 7)
        self.assertNotIn("upload_token", str(result))

    @patch.object(tt, "CHUNK", 5)
    @patch.object(tt.http.client, "HTTPSConnection")
    def test_chunk_layout_and_no_bearer(self, client):
        self.assertEqual(tt.source_info(7)["chunk_size"], 7)
        conn = client.return_value
        conn.getresponse.side_effect = [Mock(status=206), Mock(status=201)]
        tt.transfer(URL, io.BytesIO(b"x" * 13), "video/mp4", tt.source_info(13))
        calls = conn.request.call_args_list
        self.assertEqual([c.args[3]["Content-Range"] for c in calls], ["bytes 0-4/13", "bytes 5-12/13"])
        self.assertNotIn("Authorization", calls[0].args[3])
        self.assertEqual(calls[0].args[1], "/video/?upload_id=abc&upload_token=fixture")

    @patch.object(tt.http.client, "HTTPSConnection")
    def test_reject_unexpected_transfer_host(self, client):
        with self.assertRaises(ValueError):
            tt.transfer("https://example.org/a?b=c", io.BytesIO(b"x"), "video/mp4", tt.source_info(1))
        client.assert_not_called()

    @patch.dict(os.environ, {"REEL_TIKTOK_TOKEN": "fixture"})
    @patch.object(tt.http.client, "HTTPSConnection")
    def test_provider_error_does_not_leak_body(self, client):
        client.return_value.getresponse.return_value = Mock(
            status=200, read=Mock(return_value=b'{"error":{"code":"rate_limit_exceeded","message":"secret"}}'))
        with self.assertRaisesRegex(ValueError, "rate_limit_exceeded") as exc:
            tt.status("post")
        self.assertNotIn("secret", str(exc.exception))
