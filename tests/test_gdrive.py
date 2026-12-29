"""Google Drive request flow with a real video and no live account."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import gdrive


class Response(io.BytesIO):
    def __init__(self, value=b"", status=200, **headers):
        super().__init__(value)
        self.status = status
        self.getheader = headers.get


class DriveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.video = Path(temp.name) / "мой ролик.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=96x96:d=0.1",
                        "-c:v", "libx264", str(self.video)], check=True)
        self.data = self.video.read_bytes()
        network = patch("transfer_http.http.client.HTTPSConnection")
        self.connect = network.start()
        self.addCleanup(network.stop)
        self.client = self.connect.return_value
        env = patch.dict(os.environ, {"REEL_GOOGLE_DRIVE_TOKEN": "fixture-only"})
        env.start()
        self.addCleanup(env.stop)

    def test_list_and_import(self):
        self.client.getresponse.side_effect = [
            Response(b'{"files":[],"nextPageToken":"two"}'),
            Response(self.data, **{"Content-Length": str(len(self.data))})]
        self.assertEqual(gdrive.list_page("folder", "one")["nextPageToken"], "two")
        args, kwargs = self.client.request.call_args
        self.assertEqual(parse_qs(urlsplit(args[1]).query)["pageToken"], ["one"])
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fixture-only")
        out = self.video.parent / "new file.mp4"
        gdrive.download("file", out, 1)
        self.assertEqual(out.read_bytes(), self.data)
        self.assertEqual(self.client.request.call_args.args[1], "/drive/v3/files/file?alt=media")
        with self.assertRaises(ValueError):
            gdrive.download("file", out, 1)
        self.assertEqual(self.connect.call_count, 2)

    def test_reject_bad_media_and_redirects(self):
        out = self.video.with_name("new.mov")
        for reply in (Response(b"not media"), Response(self.data, **{"Content-Length": "9999999"}),
                      Response(self.data, **{"Content-Length": "99999"}),
                      Response(status=302, Location="https://invalid.example")):
            self.client.getresponse.return_value = reply
            with self.assertRaises(ValueError):
                gdrive.download("file", out, 1)
            self.assertFalse(out.exists())
        with self.assertRaises(ValueError):
            gdrive.download("../file", out, 1)
        self.assertEqual(self.connect.call_count, 4)

    def test_create_and_stream(self):
        self.assertTrue(gdrive.upload(self.video, "folder", False)["preview"])
        self.connect.assert_not_called()
        self.client.getresponse.side_effect = [
            Response(Location="https://www.googleapis.com/upload/drive/v3/files?upload_id=test"),
            Response(json.dumps({"id": "new", "size": len(self.data)}).encode())]
        sent = []
        self.client.request.side_effect = lambda method, path, body, headers: sent.append(
            (method, body.read() if method == "PUT" else json.loads(body)))
        self.assertEqual(gdrive.upload(self.video, "folder", True)["id"], "new")
        self.assertEqual(sent, [("POST", {"name": self.video.name, "parents": ["folder"]}),
                                ("PUT", self.data)])

    def test_session_origin_and_missing_token(self):
        self.client.getresponse.return_value = Response(
            Location="https://www.googleapis.com@invalid.example/upload/drive/v3/files?upload_id=test")
        with self.assertRaises(ValueError):
            gdrive.upload(self.video, "folder", True)
        self.connect.assert_called_once_with("www.googleapis.com", timeout=120)
        with patch.dict(os.environ, {"REEL_GOOGLE_DRIVE_TOKEN": ""}), self.assertRaises(ValueError):
            gdrive.list_page("root", None)
        self.assertEqual(self.connect.call_count, 1)
