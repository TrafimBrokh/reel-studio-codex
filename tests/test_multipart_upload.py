"""Resumable upload protocol tests with tiny synthetic files."""
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import multipart_upload as uploads


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Uploads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "pending parts"
        self.store = uploads.UploadStore(self.root)
        small = patch.object(uploads, "PART_SIZE", 4)
        small.start()
        self.addCleanup(small.stop)

    def test_resume_retry_and_complete(self):
        data = b"abcdef"
        start = self.store.create("Test clip.MOV", len(data), sha(data).upper())
        key = start["upload_id"]
        self.assertRegex(key, "^[a-f0-9]{32}$")
        self.assertEqual(start["next_part"], 1)
        self.assertEqual(start["part_size"], 4)
        with self.assertRaises(uploads.UploadError):
            self.store.put(key, 2, io.BytesIO(b"ef"), 2)
        for body, length, digest in [(b"abc", 4, None), (b"abc", 3, None), (b"abcd", 4, sha(b"x"))]:
            with self.assertRaises(uploads.UploadError):
                self.store.put(key, 1, io.BytesIO(body), length, digest)
            self.assertEqual(self.store.status(key), start)
            self.assertEqual(next(self.root.iterdir()).stat().st_size, 0)
        stream = io.BytesIO(b"abcdmore")
        accepted = self.store.put(key, 1, stream, 4, sha(b"abcd"))
        self.assertEqual(stream.read(), b"more")
        self.assertEqual(self.store.put(key, 1, io.BytesIO(b"abcd"), 4), accepted)
        self.assertEqual(self.store.status(key)["received"], 4)
        with self.assertRaises(uploads.UploadError):
            self.store.put(key, 1, io.BytesIO(b"ABCD"), 4)
        with self.assertRaises(uploads.UploadError):
            self.store.complete(key)
        self.store.put(key, 2, io.BytesIO(b"ef"), 2)
        with self.assertRaises(uploads.UploadError):
            self.store.put(key, 3, io.BytesIO(), 0)
        path = self.store.complete(key)
        self.assertEqual(path, self.root.resolve() / (key + ".mov"))
        self.assertEqual(path.read_bytes(), data)
        with self.assertRaises(uploads.UploadError):
            self.store.abort(key)
        self.assertTrue(path.exists())

    def test_limits_and_abort(self):
        for name, size in [("../a.mp4", 1), ("C:\\bad.mp4", 1), ("/a.mp4", 1), ("a\n.jpg", 2),
                           ("clip.mp4", True), ("a.mp4", 0), ("bad.m3u8", 1), ("a.srt", 1024**2 + 1),
                           ("too large.mp4", 10 * 1024**3 + 1)]:
            with self.assertRaises(uploads.UploadError):
                self.store.create(name, size)
        with self.assertRaises(uploads.UploadError):
            self.store.create("a.mov", 1, "invalid")
        with self.assertRaises(uploads.UploadError):
            self.store.status("../a.mp4")
        with patch.object(uploads, "MAX_ACTIVE", 1):
            key = self.store.create("clip.mp4", 10 * 1024**3)["upload_id"]
            self.assertEqual(next(self.root.iterdir()).stat().st_size, 0)
            with self.assertRaises(uploads.UploadError) as caught:
                self.store.create("second.mp4", 1)
            self.assertEqual(caught.exception.status, 429)
            self.assertTrue(self.store.abort(key)["aborted"])
            self.assertEqual(list(self.root.iterdir()), [])

    def test_disk_reserve_and_streaming(self):
        key = self.store.create("audio.wav", 4)["upload_id"]
        with patch.object(uploads.os, "fstatvfs") as stats:
            stats.return_value.f_bavail = 0
            stats.return_value.f_frsize = 1
            with self.assertRaises(uploads.UploadError) as caught:
                self.store.put(key, 1, io.BytesIO(b"1234"), 4)
            self.assertEqual(caught.exception.status, 507)
        with patch.object(uploads, "BLOCK", 2):
            stream = io.BytesIO(b"abcd")
            with patch.object(stream, "read", wraps=stream.read) as read:
                self.store.put(key, 1, stream, 4)
                self.assertEqual([call.args for call in read.call_args_list], [(2,), (2,)])
        self.assertEqual(self.store.complete(key).read_bytes(), b"abcd")

    def test_bad_whole_digest_and_changed_bytes(self):
        for bad_digest in (True, False):
            key = self.store.create("clip.jpg", 4, sha(b"1234") if bad_digest else None)["upload_id"]
            self.store.put(key, 1, io.BytesIO(b"abcd"), 4)
            if not bad_digest:
                next(self.root.iterdir()).write_bytes(b"1234")
            with self.assertRaises(uploads.UploadError):
                self.store.complete(key)
            self.store.abort(key)

    def test_symlink_swap_and_conflicting_writers(self):
        key = self.store.create("clip.mp4", 4)["upload_id"]
        stream = io.BytesIO(b"abcd")
        read = stream.read

        def concurrent(n):
            with self.assertRaises(uploads.UploadError) as caught:
                self.store.abort(key)
            self.assertEqual(caught.exception.status, 409)
            return read(n)

        stream.read = concurrent
        self.store.put(key, 1, stream, 4)
        staged = next(self.root.iterdir())
        outside = self.root.parent / "other"
        staged.rename(outside)
        staged.symlink_to(outside)
        with self.assertRaises(uploads.UploadError):
            self.store.complete(key)
        with self.assertRaises(uploads.UploadError):
            self.store.abort(key)
        self.assertEqual(outside.read_bytes(), b"abcd")

    def test_client_resumes_without_resending_accepted_bytes(self):
        path = self.root.parent / "source clip.mp4"
        path.write_bytes(b"123456789")
        key = self.store.create(path.name, 9, sha(path.read_bytes()))["upload_id"]
        self.store.put(key, 1, io.BytesIO(b"1234"), 4)
        sent = []

        def request(port, route, body=None, length=None, digest=None):
            self.assertEqual(port, 8766)
            if route == "/" + key:
                return self.store.status(key)
            if route == "/" + key + "/complete":
                self.assertEqual(self.store.complete(key).read_bytes(), path.read_bytes())
                return {"id": "registered"}
            number = int(route.rsplit("/", 1)[1])
            sent.append(number)
            return self.store.put(key, number, io.BytesIO(b"".join(body)), length, digest)

        with patch.object(uploads, "_request", request), patch("sys.stderr", io.StringIO()):
            path.write_bytes(b"12345678X")
            with self.assertRaises(ValueError):
                uploads.send(path, 8766, key)
            path.write_bytes(b"123456789")
            self.assertEqual(uploads.send(path, 8766, key), {"id": "registered"})
        self.assertEqual(sent, [2, 3])


if __name__ == "__main__":
    unittest.main()
