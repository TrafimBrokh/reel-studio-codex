import http.client
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import tiktok_publish as tt

CREATOR = dict(creator_username="demo", creator_nickname="<Creator>", max_video_post_duration_sec=60,
               privacy_level_options=["PUBLIC_TO_EVERYONE", "SELF_ONLY"], stitch_disabled=True,
               comment_disabled=False, duet_disabled=False)
VIDEO = dict(file="a.mp4", duration=3)
FORM = dict(privacy="SELF_ONLY", title="Snow", consent="on")


class Direct(unittest.TestCase):
    @patch.object(tt.tiktok, "api", return_value=CREATOR)
    def test_account_and_duration(self, api):
        self.assertEqual(tt.creator("demo", 3), CREATOR)
        for args in [("someone-else", 3), ("demo", 61)]:
            with self.assertRaises(ValueError):
                tt.creator(*args)

    def test_default_and_restricted_controls(self):
        page = tt.review(CREATOR, VIDEO, "</textarea><script>").decode()
        self.assertIn("&lt;Creator&gt;", page)
        self.assertNotIn("</textarea><script>", page)
        self.assertIn('name="stitch" disabled', page)
        self.assertIn('<option value="" selected disabled>', page)
        settings = tt.settings(FORM, CREATOR)
        self.assertTrue(all(settings["disable_" + k] for k in tt.INTERACTIONS))
        for extra in [dict(consent=""), dict(privacy=""), dict(privacy="FOLLOWER_OF_CREATOR"),
                      dict(commercial="on"), dict(partner="on", commercial="on"),
                      dict(stitch="on"), dict(title="🟠" * 1101)]:
            with self.assertRaises(ValueError):
                tt.settings(dict(FORM, **extra), CREATOR)
        post = tt.settings(dict(FORM, privacy="PUBLIC_TO_EVERYONE", commercial="on",
                                partner="on", comment="on", aigc="on"), CREATOR)
        self.assertTrue(post["brand_content_toggle"] and post["is_aigc"])
        self.assertFalse(post["disable_comment"])

    @patch.object(tt.tiktok, "api", return_value=CREATOR)
    @patch.object(tt.tiktok, "upload", return_value={"publish_id": "test", "status": "PROCESSING_UPLOAD"})
    @patch.object(tt.tiktok, "inspect", return_value=VIDEO)
    def test_offline_preview_and_local_consent_gate(self, inspect, upload, api):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "a.mp4"
            path.write_bytes(b"012345")
            with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                tt.start(path, None, "approved")
                self.assertTrue(json.loads(stdout.getvalue())["dry_run"])
                api.assert_not_called()
            with tt.ThreadingHTTPServer(("127.0.0.1", 0), tt.Review) as server:
                server.path, server.identity, server.video = path, tt.identity(path), VIDEO
                server.username, server.title = "demo", ""
                server.lock, server.used = threading.Lock(), False
                server.host, server.prefix = "127.0.0.1:" + str(server.server_port), "/session/"
                thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .03})
                thread.start()

                def request(route="", fields=None, **extra):
                    conn = http.client.HTTPConnection(server.host, timeout=3)
                    try:
                        headers = {"Content-Type": "application/x-www-form-urlencoded",
                                   "Origin": "http://" + server.host, **extra}
                        conn.request("GET" if fields is None else "POST", server.prefix + route,
                                     None if fields is None else urlencode(fields), headers)
                        reply = conn.getresponse()
                        return reply.status, reply.read()
                    finally:
                        conn.close()

                try:
                    self.assertIn(b"@demo", request()[1])
                    self.assertEqual(request("preview", Range="bytes=1-3"), (206, b"123"))
                    self.assertEqual(request("publish", FORM, Origin="http://example.org")[0], 403)
                    self.assertEqual(request("publish", {"privacy": "SELF_ONLY"})[0], 400)
                    upload.assert_not_called()
                    self.assertEqual(request("publish", FORM)[0], 200)
                    self.assertEqual(request("publish", FORM)[0], 409)
                    upload.assert_called_once_with(path, tt.settings(FORM, CREATOR))
                finally:
                    server.shutdown()
                    thread.join(timeout=3)
