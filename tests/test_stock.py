"""Exercise the API boundary with fixtures and an actual local FFmpeg remux."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import stock

VIDEO = dict(id=77, url="https://www.pexels.com/video/example-77/", duration=2,
             width=3840, height=2160, user=dict(name="Sample", url="https://www.pexels.com/@sample"),
             video_files=[
                 dict(id=i, width=w, height=h, file_type="video/mp4",
                      link=f"https://videos.pexels.com/sample/{i}.mp4?signature=temporary")
                 for i, (w, h) in enumerate([(320, 180), (1280, 720), (3840, 2160), (None, None)])
             ])


class Stock(unittest.TestCase):
    @patch.dict(os.environ, PEXELS_API_KEY="testOnly")
    def test_metadata_only(self):
        with patch.object(stock, "_open", return_value=io.BytesIO(json.dumps({"videos": [VIDEO]}).encode())) as op:
            result = stock.search("sea & sun", "portrait", 3)
        op.assert_called_once_with(stock.API + "search?query=sea+%26+sun&per_page=3&orientation=portrait",
                                   "testOnly")
        self.assertNotIn("signature", json.dumps(result))
        self.assertEqual(result["results"][0]["creator"], "Sample")

    def test_refusals(self):
        with patch.dict(os.environ, PEXELS_API_KEY=""), self.assertRaises(ValueError):
            stock.search("forest")
        with self.assertRaises(ValueError):
            stock._select(VIDEO, 120)
        for url in ("http://videos.pexels.com/a", "https://videos.pexels.com.example.org/a",
                    "https://user@videos.pexels.com/a", "file:///etc/hosts"):
            with self.assertRaises(ValueError):
                stock._media_url(url)
        req = Request(stock.API)
        req.add_unredirected_header("Authorization", "testOnly")
        with self.assertRaises(ValueError):
            stock._Redirects().redirect_request(req, None, 302, "", {}, VIDEO["video_files"][0]["link"])

    @patch.dict(os.environ, PEXELS_API_KEY="testOnly")
    def test_remux_and_credit(self):
        with tempfile.TemporaryDirectory() as temp:
            path, dest = Path(temp) / "input.mp4", Path(temp) / "test folder"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x96",
                            "-f", "lavfi", "-i", "anullsrc", "-t", "0.3", "-c:v", "libx264",
                            "-c:a", "aac", str(path)], check=True)
            data = io.BytesIO(path.read_bytes())
            data.headers = {"Content-Length": str(path.stat().st_size)}
            with patch.object(stock, "_open", side_effect=[io.BytesIO(json.dumps(VIDEO).encode()), data]) as op:
                receipt = stock.download(77, dest)
                with self.assertRaises(FileExistsError):
                    stock.download(77, dest)
            self.assertEqual(op.call_count, 2)
            op.assert_called_with(VIDEO["video_files"][1]["link"])
            self.assertEqual(receipt["file_id"], 1)
            credit = (dest / "credit.json").read_text()
            self.assertNotIn("signature", credit)
            self.assertNotIn("testOnly", credit)
            self.assertEqual(json.loads(credit)["creator"], "Sample")
            streams = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                              "stream=codec_type", "-of", "json", receipt["output"]])
            self.assertEqual(json.loads(streams)["streams"], [{"codec_type": "video"}])

    def test_download_size_limit(self):
        response = io.BytesIO(b"longer than allowed")
        response.headers = {}
        with tempfile.TemporaryDirectory() as temp, patch.object(stock, "MAX_BYTES", 8), \
                patch.object(stock, "_open", return_value=response), self.assertRaises(ValueError):
            stock._fetch(VIDEO["video_files"][0]["link"], Path(temp) / "sample.mp4")
