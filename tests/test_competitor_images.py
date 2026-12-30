"""Private still imports. All network and DNS operations are mocked."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import competitor_images as images
import stream_import

HOST = "scontent-cdg4-1.cdninstagram.com"
FIRST = "https://" + HOST + "/v/t51-1/private-path.jpg?sig=private-query"
SECOND = "https://scontent.xx.fbcdn.net/assets/second.png"
STILL = dict(type="Image", displayUrl=FIRST)
ALBUM = dict(type="Sidecar", childPosts=[STILL, dict(type="Photo", displayUrl=SECOND)])


class Response(io.BytesIO):
    def __init__(self, data, mime="image/png", status=200, **headers):
        super().__init__(data)
        self.status = status
        headers["Content-Type"] = mime
        self.getheader = headers.get


def png(color="red", size=(10, 8), **kwargs):
    output = io.BytesIO()
    Image.new("RGBA", size, color).save(output, "PNG", **kwargs)
    return output.getvalue()


class StillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "media"
        self.data = Path(temp.name) / "dataset.json"
        self.dataset([ALBUM, STILL, dict(type="Video", displayUrl=FIRST)])
        blocking = patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS lookup"))
        self.resolve = blocking.start()
        self.addCleanup(blocking.stop)
        self.net = patch.object(stream_import, "PublicHTTPS")
        self.connect = self.net.start()
        self.addCleanup(self.net.stop)
        self.client = self.connect.return_value

    def dataset(self, rows):
        self.data.write_text(json.dumps({"items": rows}), encoding="utf-8")

    def cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            images.main(["--dataset", str(self.data), "--out", str(self.out), "--rows", *map(str, args)])
        for hidden in ("private-path", "private-query", "https://", "second.png"):
            self.assertNotIn(hidden, output.getvalue())
        return json.loads(output.getvalue())

    def manifest(self):
        return json.loads((self.out / "media.json").read_text(encoding="utf-8"))

    def test_preview_requested_rows_in_order_offline(self):
        report = self.cli(2, 1, 3)
        self.assertTrue(report["preview"])
        self.assertEqual(report["requests"], [dict(row=2, slide=1, host=HOST), dict(row=1, slide=1, host=HOST),
                                              dict(row=1, slide=2, host="scontent.xx.fbcdn.net")])
        self.assertEqual(report["excluded"][0]["row"], 3)
        self.assertFalse(self.out.exists())
        self.connect.assert_not_called()
        self.resolve.assert_not_called()

    def test_filters_apply_to_each_slide_and_child_posts_take_precedence(self):
        for url in (None, {}, "https://127.0.0.1/a.jpg", "https://other.invalid/a.png",
                    FIRST.replace(HOST, "evilcdninstagram.com"), FIRST.replace(HOST, HOST + ".bad.test"),
                    FIRST.replace(HOST, "name@" + HOST), FIRST.replace(HOST, HOST + ":443"),
                    FIRST.replace("https", "http"), FIRST.replace(".jpg", ".mp4"), FIRST.replace(".jpg", ".aac"),
                    FIRST + "#x", FIRST + "\n", FIRST + "\\foo", FIRST.replace("/v/", "//")):
            with self.subTest(url=url):
                self.assertIsNone(images.image_host(url))
                with self.assertRaises(ValueError):
                    images.image_urls(dict(type="Carousel", images=[FIRST, url]))
        self.assertEqual(images.image_urls(dict(ALBUM, images=[SECOND])), [FIRST, SECOND])
        self.assertEqual(images.image_urls(dict(type="Carousel", images=[SECOND, FIRST])), [SECOND, FIRST])
        for bad in (None, [], [STILL, None], [STILL] * 21, [STILL, dict(type="Video", displayUrl=SECOND)]):
            with self.assertRaises(ValueError):
                images.image_urls(dict(ALBUM, childPosts=bad, images=[FIRST], displayUrl=SECOND))

    def test_no_poster_fallback(self):
        overrides = [dict(type="Reel"), dict(isVideo=True), dict(videoUrl="x"), dict(mediaType=2),
                     dict(type="Sidecar"), dict(type=None), dict(url="https://www.instagram.com/reel/abc/")]
        self.dataset([dict(STILL, **x) for x in overrides])
        report = self.cli(*range(1, len(overrides) + 1), "--execute")
        self.assertEqual(len(report["excluded"]), len(overrides))
        self.assertEqual(self.manifest(), {})
        self.connect.assert_not_called()

    def test_private_manifest_exact_requests_and_clean_pixels(self):
        exif = Image.Exif()
        exif[270], exif[274] = "private-query", 6
        self.client.getresponse.side_effect = [Response(png(exif=exif)), Response(png((255, 0, 0, 0)))]
        report = self.cli(1, "--execute")
        self.assertEqual(report["saved_rows"], [1])
        self.assertEqual([x.args[0] for x in self.connect.call_args_list], [HOST, "scontent.xx.fbcdn.net"])
        self.assertEqual([x.args for x in self.client.request.call_args_list],
                         [("GET", "/v/t51-1/private-path.jpg?sig=private-query"), ("GET", "/assets/second.png")])
        for call in self.client.request.call_args_list:
            self.assertEqual(list(call.kwargs["headers"]), ["Accept"])
        names = ["row-1-slide-01.jpg", "row-1-slide-02.jpg"]
        self.assertEqual(self.manifest(), {"1": {"slides": names}})
        for path in [self.out, *self.out.iterdir()]:
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            if path.is_file():
                self.assertNotIn(b"private-", path.read_bytes())
        with Image.open(self.out / names[0]) as first, Image.open(self.out / names[1]) as second:
            self.assertEqual(first.format, "JPEG")
            self.assertEqual(first.size, (8, 10))
            self.assertFalse(first.getexif())
            self.assertGreater(first.getpixel((0, 0))[0], 240)
            self.assertEqual(second.getpixel((0, 0)), (255, 255, 255))

    def test_redirect_rolls_back_whole_album_preserves_later_rows(self):
        self.dataset([dict(ALBUM, childPosts=[STILL] * 3), STILL])
        self.client.getresponse.side_effect = [Response(png()), Response(b"", status=302, Location=FIRST),
                                               Response(png())]
        report = self.cli(1, 2, "--execute")
        self.assertEqual(report["excluded"][0]["slide"], 2)
        self.assertEqual([x["row"] for x in report["requests"]], [1, 1, 2])
        self.assertEqual(self.client.request.call_count, 3)
        self.assertEqual(self.manifest(), {"2": {"slides": ["row-2-slide-01.jpg"]}})
        self.assertEqual(sorted(path.name for path in self.out.iterdir()), ["media.json", "row-2-slide-01.jpg"])

    def test_payload_limits_and_animated_files(self):
        animated = png(save_all=True, append_images=[Image.new("RGBA", (10, 8), "blue")])
        responses = [Response(png(), "video/mp4"), Response(png(), "image/jpeg"), Response(animated),
                     Response(b"x" * 2049), Response(b"invalid"), Response(png(), **{"Content-Length": "1"}),
                     Response(b"", **{"Content-Length": "99999999"}), Response(png(size=(8193, 1)))]
        self.dataset([STILL] * len(responses))
        self.client.getresponse.side_effect = responses
        with patch.object(images, "MAX_BYTES", 2048):
            report = self.cli(*range(1, len(responses) + 1), "--execute")
        self.assertEqual(len(report["excluded"]), len(responses))
        self.assertEqual(self.manifest(), {})
        with patch.object(images, "MAX_PIXELS", 79), self.assertRaises(ValueError):
            images.sanitize(png(), "PNG")

    def test_rejects_mixed_public_private_answers_before_connect(self):
        self.net.stop()
        self.resolve.side_effect = None
        self.resolve.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
                                     for ip in ("8.8.8.8", "127.0.0.1")]
        with patch("socket.socket") as sock:
            self.cli(2, "--execute")
            sock.assert_not_called()
        self.assertEqual(self.manifest(), {})

    def test_rejects_invalid_scope_and_reuse_before_requests(self):
        for args in ((1, 1, "--execute"), (0, "--execute"), (4, "--execute"), (1, "--exec")):
            with self.assertRaises(SystemExit):
                self.cli(*args)
        self.dataset([dict(type="Carousel", images=[FIRST] * 20)] * 4)
        with self.assertRaises(SystemExit):
            self.cli(1, 2, 3, 4, "--execute")
        self.assertFalse(self.out.exists())
        self.out.mkdir()
        with self.assertRaises(SystemExit):
            self.cli(1, "--execute")
        self.connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
