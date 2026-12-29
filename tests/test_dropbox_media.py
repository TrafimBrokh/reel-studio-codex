"""Offline flow tests for the Dropbox transfer CLI."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import dropbox_media as db


class Response(io.BytesIO):
    def __init__(self, value, status=200):
        super().__init__(value if isinstance(value, bytes) else json.dumps(value).encode())
        self.status = status

    def getheader(self, name):
        return None


class DropboxMediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.video = Path(temp.name) / "one clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=96x96:d=0.1",
                        "-c:v", "libx264", str(self.video)], check=True)
        self.data = self.video.read_bytes()
        self.result = {"id": "id:one", "size": len(self.data)}
        network = patch("transfer_http.http.client.HTTPSConnection")
        self.connect = network.start()
        self.addCleanup(network.stop)
        self.client = self.connect.return_value
        env = patch.dict(os.environ, {"REEL_DROPBOX_TOKEN": "fixture-only"})
        env.start()
        self.addCleanup(env.stop)

    def test_list_continue_and_import(self):
        self.client.getresponse.side_effect = [
            Response({"entries": [], "has_more": True, "cursor": "next"}),
            Response({"entries": [{"name": "take.mp4"}], "has_more": False}),
            Response(self.data)]
        self.assertEqual(db.list_page("/", None)["cursor"], "next")
        self.assertEqual(json.loads(self.client.request.call_args.kwargs["body"])["path"], "")
        self.assertEqual(db.list_page("/", "next"), {"entries": [{"name": "take.mp4"}]})
        self.assertEqual(self.client.request.call_args.args[1], "/2/files/list_folder/continue")
        out = self.video.with_name("new.mp4")
        db.download("/ролик.mp4", out, 1)
        self.assertEqual(out.read_bytes(), self.data)
        args, kwargs = self.client.request.call_args
        self.assertEqual(args[1], "/2/files/download")
        header = kwargs["headers"]["Dropbox-API-Arg"]
        self.assertTrue(header.isascii())
        self.assertEqual(json.loads(header)["path"], "/ролик.mp4")
        with self.assertRaises(ValueError):
            db.download("/ролик.mp4", out, 1)
        self.assertEqual(self.connect.call_count, 3)

    def test_preview_and_no_overwrite(self):
        self.assertTrue(db.upload(self.video, "/out.mp4", False)["preview"])
        for bad in ("/../clip.mp4", "clip.mp4", "/somewhere/clip.mov", "/file\nname.mp4"):
            with self.assertRaises(ValueError):
                db.upload(self.video, bad, True)
        self.connect.assert_not_called()
        self.client.getresponse.return_value = Response(self.result)
        self.assertEqual(db.upload(self.video, "/new.mp4", True), self.result)
        params = json.loads(self.client.request.call_args.kwargs["headers"]["Dropbox-API-Arg"])
        self.assertEqual(params, {"path": "/new.mp4", "mode": "add", "autorename": False,
                                  "strict_conflict": True})
        self.client.getresponse.return_value = Response({"error": "path/conflict"}, 409)
        with self.assertRaisesRegex(ValueError, "409"):
            db.upload(self.video, "/existing.mp4", True)
        self.assertEqual(self.connect.call_count, 2)

    def test_streamed_session(self):
        size = len(self.data)
        step = (size + 2) // 3
        self.client.getresponse.side_effect = [
            Response({"session_id": "session"}), Response(None), Response(self.result)]
        with patch.object(db, "CHUNK", step):
            db.upload(self.video, "/new.mp4", True)
        calls = self.client.request.call_args_list
        self.assertEqual([x.args[1].split("/")[-1] for x in calls], ["start", "append_v2", "finish"])
        self.assertEqual(b"".join(x.kwargs["body"] for x in calls), self.data)
        for i, call in enumerate(calls[1:], 1):
            arg = json.loads(call.kwargs["headers"]["Dropbox-API-Arg"])
            self.assertEqual(arg["cursor"], {"offset": i*step, "session_id": "session"})
        self.assertTrue(arg["commit"]["strict_conflict"])
