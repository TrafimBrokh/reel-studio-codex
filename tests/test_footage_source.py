"""Exercise the direct-original boundary without making network requests."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import stream_import
from footage_source import direct_video


class Response(io.BytesIO):
    def __init__(self, data=b"clip", status=200, **headers):
        super().__init__(data)
        self.status = status
        self.getheader = headers.get


class DirectVideoTests(unittest.TestCase):
    host = "files.example"
    url = "https://files.example/private%20name.MP4?signature=fixture"

    def setUp(self):
        connection = patch.object(stream_import, "PublicHTTPS")
        self.connect = connection.start()
        self.addCleanup(connection.stop)
        self.client = self.connect.return_value

    def test_exact_host_retains_signed_route_only_for_request(self):
        self.client.getresponse.return_value = Response(**{"Content-Type": "video/mp4; charset=binary"})
        with direct_video(self.url, self.host.upper(), 4) as path:
            self.assertEqual(path.read_bytes(), b"clip")
            self.assertEqual(path.name, "original.mp4")
            self.assertEqual(path.parent.stat().st_mode & 0o077, 0)
        self.assertFalse(path.parent.exists())
        self.connect.assert_called_once_with(self.host, timeout=60)
        self.client.request.assert_called_once_with("GET", "/private%20name.MP4?signature=fixture", headers={})

    def test_rejects_non_direct_or_unapproved_before_request(self):
        for url, host in [
                (self.url, "example"), (self.url, "*.example"), (self.url, None),
                ("http://files.example/v.mp4", self.host), ("https://files.example:443/v.mp4", self.host),
                ("https://files.example/v.mp4/", self.host), ("https://files.example/v.m3u8?v=file.mp4", self.host),
                ("https://files.example/v.wav", self.host), ("https://files.example/page", self.host),
                ("https://files.example@else.example/v.mp4", "else.example"),
                ("https://drive.google.com/file/d/v.mp4", "drive.google.com"),
                ("https://www.dropbox.com/s/key/v.mp4", "www.dropbox.com"),
                ("https://www.youtube.com/v.mp4", "www.youtube.com")]:
            with self.subTest(url=url, host=host), self.assertRaises(ValueError):
                with direct_video(url, host, 4):
                    self.fail("Unexpected video")
        for limit in (True, 0, -1, 4.5, stream_import.LIMIT + 1):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                with direct_video(self.url, self.host, limit):
                    self.fail("Unexpected video")
        self.connect.assert_not_called()

    def test_redirect_mime_and_bounded_stream(self):
        for response in [Response(status=302), Response(b""), Response(b"extra"),
                         Response(**{"Content-Length": "5"}), Response(b"a", **{"Content-Length": "2"}),
                         Response(**{"Content-Type": "text/html"}),
                         Response(**{"Content-Type": "application/vnd.apple.mpegurl"})]:
            self.client.getresponse.return_value = response
            with self.assertRaises(ValueError):
                with direct_video(self.url, self.host, 4):
                    self.fail("Unexpected video")
            self.assertTrue(response.closed)

    def test_transfer_failure_is_private_and_cleaned_up(self):
        self.client.getresponse.return_value = Response()

        def partial(response, target, expected, limit):
            target.write_bytes(response.read(1))
            raise OSError(self.url)

        with patch.object(stream_import, "_copy", side_effect=partial) as copying:
            with self.assertRaises(ValueError) as error:
                with direct_video(self.url, self.host, 4):
                    self.fail("Unexpected video")
            self.assertNotIn("signature", str(error.exception))
            self.assertFalse(copying.call_args.args[1].parent.exists())

    def test_consumer_failure_propagates_after_cleanup(self):
        self.client.getresponse.return_value = Response()
        with self.assertRaisesRegex(ValueError, "consumer failed"):
            with direct_video(self.url, self.host, 4) as path:
                raise ValueError("consumer failed")
        self.assertFalse(path.parent.exists())


if __name__ == "__main__":
    unittest.main()
