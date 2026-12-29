"""Offline checks for bounded URL imports. All external connections are mocked."""
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import stream_import as media


class Response(io.BytesIO):
    def __init__(self, value, status=200, **headers):
        super().__init__(json.dumps(value).encode() if isinstance(value, dict) else value)
        self.status = status
        self.getheader = headers.get


class AddressTests(unittest.TestCase):
    def test_public_dns_is_pinned_and_mixed_answers_fail_closed(self):
        def answer(address):
            return socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)

        with patch("socket.getaddrinfo") as resolve, patch("socket.socket") as sock, \
                patch("ssl.create_default_context") as tls:
            conn = media.PublicHTTPS("files.example", timeout=10)
            for address in ("127.0.0.1", "10.1.2.3", "100.64.0.1", "169.254.169.254", "0.0.0.0",
                            "224.1.2.3", "240.1.2.3", "::1", "fe80::1", "::ffff:127.0.0.1",
                            "2002:7f00:1::1", "64:ff9b::a00:1", "fd00::1"):
                resolve.return_value = [answer("8.8.8.8"), answer(address)]
                with self.assertRaises(ValueError):
                    conn.connect()
            sock.assert_not_called()
            resolve.reset_mock()
            resolve.return_value = [answer("8.8.8.8")]
            conn.connect()
            resolve.assert_called_once()
            sock.return_value.connect.assert_called_once_with(("8.8.8.8", 443))
            tls.return_value.wrap_socket.assert_called_once_with(sock.return_value, server_hostname="files.example")
            conn.close()


class Imports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "new media"
        buf = io.BytesIO()
        Image.new("RGB", (4, 4), "yellow").save(buf, "PNG")
        self.png = buf.getvalue()
        self.item = dict(name="../../clip.png", id="a", capabilities={"canDownload": True}, size=len(self.png))
        network = patch.object(media, "PublicHTTPS")
        self.connect = network.start()
        self.addCleanup(network.stop)
        self.client = self.connect.return_value
        env = patch.dict(os.environ, {"REEL_GOOGLE_DRIVE_TOKEN": "fixture",
                                     "REEL_DROPBOX_TOKEN": "other-fixture"})
        env.start()
        self.addCleanup(env.stop)

    def transfer(self, url="https://files.example/a.png", **kwargs):
        return media.fetch_source(url, self.out, allowed_hosts=[urlsplit(url).hostname], **kwargs)

    def test_opt_in_and_explicit_origins(self):
        with self.assertRaises(ValueError):
            media.fetch_source("https://files.example/a.png", self.out)
        for url in ("http://files.example/a.png", "https://a@files.example/a.png",
                    "https://files.example:443/a.png", "https://files.example//a.png",
                    "https://files.example/a.m3u8", "https://www.youtube.com/a.mp4",
                    "https://files.example/a.png#frag", "https://files.example/a.png\n",
                    "https://127.0.0.1/a.png", "https://localhost/a.png",
                    "https://drive.google.com/drive/folders/../file",
                    "https://www.dropbox.com/scl/fo/key/a.png"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.transfer(url)
        self.connect.assert_not_called()

    def test_stream_and_cli(self):
        self.client.getresponse.return_value = Response(self.png, **{"Content-Length": str(len(self.png))})
        with redirect_stdout(io.StringIO()) as output:
            media.main(["https://files.example/some%20image.PNG?token=fake", "--out", str(self.out),
                        "--allow-host", "files.example"])
        self.assertNotIn("fake", output.getvalue())
        path, = json.loads(output.getvalue())["imported"]
        self.assertEqual(Path(path).read_bytes(), self.png)
        self.client.request.assert_called_once_with("GET", "/some%20image.PNG?token=fake", headers={})

    def test_size_completeness_redirect_and_invalid_payload(self):
        for res in (Response(self.png, status=302), Response(b""),
                    Response(self.png, **{"Content-Length": "99999999"}),
                    Response(self.png, **{"Content-Length": "1"}),
                    Response(self.png + b"x"), Response(b"<html>not an image</html>")):
            self.client.getresponse.return_value = res
            with self.assertRaises(ValueError):
                self.transfer(max_bytes=len(self.png))
            self.assertEqual(list(self.out.iterdir()), [])

    def test_drive_folder_pagination_and_safe_names(self):
        self.client.getresponse.side_effect = [
            Response({"files": [dict(self.item, resourceKey="one"), {"name": "document.pdf"}],
                      "nextPageToken": "more"}),
            Response({"files": [dict(self.item, id="b")]}),
            Response(self.png), Response(self.png)]
        paths = self.transfer("https://drive.google.com/drive/u/0/folders/test?resourcekey=key")
        self.assertEqual(len(set(paths)), 2)
        self.assertTrue(all(path.parent == self.out and path.read_bytes() == self.png for path in paths))
        first, second, third, fourth = self.client.request.call_args_list
        self.assertEqual(first.kwargs["headers"]["X-Goog-Drive-Resource-Keys"], "test/key")
        self.assertEqual(parse_qs(urlsplit(second.args[1]).query)["pageToken"], ["more"])
        self.assertEqual(third.kwargs["headers"]["X-Goog-Drive-Resource-Keys"], "a/one")
        self.assertIn("files/b?alt=media", fourth.args[1])
        self.assertEqual(fourth.kwargs["headers"]["Authorization"], "Bearer fixture")

    def test_drive_limit_permissions_and_rollback(self):
        folder = "https://drive.google.com/drive/folders/test"
        page = Response({"files": [self.item, dict(self.item, id="another")]})
        self.client.getresponse.return_value = page
        with self.assertRaises(ValueError):
            self.transfer(folder, max_files=1)
        self.client.getresponse.assert_called_once()
        self.client.getresponse.return_value = Response(dict(self.item, capabilities={"canDownload": False}))
        with self.assertRaises(ValueError):
            self.transfer("https://drive.google.com/file/d/a/view")
        self.client.getresponse.side_effect = [
            Response({"files": [self.item, dict(self.item, id="another")]}),
            Response(self.png), Response(self.png[:-2])]
        with self.assertRaises(ValueError):
            self.transfer(folder)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_dropbox_shared_file(self):
        url = "https://www.dropbox.com/scl/fi/test/take.png?rlkey=example&dl=0"
        self.client.getresponse.return_value = Response(self.png)
        result, = self.transfer(url)
        self.assertEqual(result.read_bytes(), self.png)
        self.connect.assert_called_once_with("content.dropboxapi.com", timeout=60)
        args, kwargs = self.client.request.call_args
        self.assertEqual(args, ("POST", "/2/sharing/get_shared_link_file"))
        self.assertEqual(json.loads(kwargs["headers"]["Dropbox-API-Arg"]), {"url": url})
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer other-fixture")


if __name__ == "__main__":
    unittest.main()
