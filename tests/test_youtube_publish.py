import os
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import youtube_api as yt
import youtube_publish as upload


class YouTubeUpload(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.video = Path(folder.name)/"my export.mp4"
        self.video.write_bytes(b"fixture")
        self.args = Mock(video=self.video, title="Example", description="Caption", kids=None,
                         synthetic=None, privacy="private", send=False)

    @patch("youtube_api.http.client.HTTPSConnection")
    def test_preview_offline(self, https):
        result = upload.publish(self.args)
        self.assertTrue(result["dryRun"])
        self.assertEqual(result["metadata"]["status"], {"privacyStatus": "private"})
        https.assert_not_called()

    @patch.dict(os.environ, {"YOUTUBE_ACCESS_TOKEN": "fixture"})
    @patch("youtube_api.http.client.HTTPSConnection")
    def test_send(self, https):
        self.args.send = True
        init, done = Mock(status=200), Mock(status=201)
        init.getheader.return_value = yt.UPLOAD + "?upload_id=abc"
        done.read.return_value = b'{"id":"0123456789A","status":{"privacyStatus":"private"}}'
        https.return_value.getresponse.side_effect = [init, done]
        received = []

        def capture(method, path, body, headers):
            received.append((method, path, body.read() if method == "PUT" else json.loads(body), headers))

        https.return_value.request.side_effect = capture
        self.assertEqual(upload.publish(self.args)["privacy"], "private")
        self.assertEqual(received[0][2]["status"]["privacyStatus"], "private")
        self.assertIn("notifySubscribers=false", received[0][1])
        self.assertEqual(received[1][2], b"fixture")
        self.assertEqual(received[1][3]["Content-Length"], "7")

    @patch.dict(os.environ, {"YOUTUBE_ACCESS_TOKEN": "fixture"})
    @patch("youtube_api.http.client.HTTPSConnection")
    def test_untrusted_location_and_redirect(self, https):
        self.args.send = True
        response = https.return_value.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "https://www.googleapis.com.example.org/upload/youtube/v3/videos"
        with self.assertRaisesRegex(ValueError, "endpoint"):
            upload.publish(self.args)
        self.assertEqual(https.call_count, 1)
        response.status = 307
        with self.assertRaisesRegex(ValueError, "307"):
            upload.publish(self.args)
        self.assertEqual(https.call_count, 2)
