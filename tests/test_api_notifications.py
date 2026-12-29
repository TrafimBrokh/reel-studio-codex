"""Simulate DNS, TLS and a clock without opening any real connections."""
import hashlib
import hmac
import io
import json
import secrets
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import api_notifications as notices
import api_ops

URL = "https://receiver.example:8443/events"


def address(ip):
    return socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 8443)


class VideoEvents(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = secrets.token_urlsafe(32)
        self.receiver = notices.Receiver(URL, self.key)
        self.job = dict(id=secrets.token_hex(16), state="done", format="mp4", prompt="private text",
                        result="private route", project="private project")

    def test_operator_settings(self):
        for url in ["http://receiver.example", "https://user@receiver.example/", URL + "?token=no",
                    URL + "#fragment", "https://127.0.0.1", "https://localhost/", "https://a.local/",
                    "https://[::1]/events", "https://abc.example:0", URL + "\n"]:
            with self.assertRaises(ValueError):
                notices.Receiver(url, self.key)
        with self.assertRaises(ValueError):
            notices.Receiver(URL, "weak")
        with self.assertRaises(ValueError):
            notices.event(dict(self.job, state="running"))
        with self.assertRaises(ValueError):
            notices.event(dict(self.job, id="not a job"))
        ops = api_ops.ApiOps(self.root)
        ops.finished(self.job)
        self.assertEqual(ops.describe(self.job), self.job)
        ops.close()
        self.assertFalse(list(self.root.iterdir()))

    @patch("api_notifications.socket.socket")
    @patch("api_notifications.socket.getaddrinfo")
    def test_only_public_dns_answers(self, dns, sock):
        for ip in ["127.0.0.1", "169.254.169.254", "10.0.0.1", "192.168.9.9", "100.64.0.1",
                   "224.1.1.1", "0.0.0.0", "192.0.0.8", "::1", "fd00::1", "ff00::", "fe80::a",
                   "::ffff:127.0.0.1", "64:ff9b::a00:1", "2002:7f00:1::1"]:
            dns.return_value = [address("8.8.8.8"), address(ip)]
            with self.assertRaises(ValueError, msg=ip):
                self.receiver.send(self.job)
        sock.assert_not_called()

    @patch("api_notifications.ssl.create_default_context")
    @patch("api_notifications.socket.socket")
    @patch("api_notifications.socket.getaddrinfo")
    def test_pinned_tls_request_and_signature(self, dns, sock, tls):
        dns.return_value = [address("8.8.8.8")]
        wire = tls.return_value.wrap_socket.return_value
        wire.makefile.return_value = io.BytesIO(b"HTTP/1.1 204 OK\r\n\r\n")
        self.receiver.send(self.job)
        dns.assert_called_once()
        raw = sock.return_value.__enter__.return_value
        raw.connect.assert_called_once_with(("8.8.8.8", 8443))
        tls.return_value.wrap_socket.assert_called_once_with(raw, server_hostname="receiver.example")
        head, body = b"".join(call.args[0] for call in wire.sendall.call_args_list).split(b"\r\n\r\n")
        lines = head.decode().split("\r\n")
        self.assertEqual(lines[0], "POST /events HTTP/1.1")
        headers = dict(line.split(": ", 1) for line in lines[1:])
        self.assertEqual(headers["Host"], "receiver.example:8443")
        self.assertEqual(json.loads(body), {"event": "video.done", "id": self.job["id"], "format": "mp4"})
        signature = hmac.new(self.key.encode(), headers["X-Reel-Timestamp"].encode() + b"." + body,
                             hashlib.sha256).hexdigest()
        self.assertEqual(headers["X-Reel-Signature"], "sha256=" + signature)
        wire.makefile.return_value = io.BytesIO(b"HTTP/1.1 307 Redirect\r\nLocation: /evil\r\n\r\n")
        with self.assertRaises(RuntimeError):
            self.receiver.send(self.job)
        self.assertEqual(dns.call_count, 2)

    @patch("api_notifications.time.time", return_value=100)
    def test_durable_retry_limits(self, clock):
        box = notices.Outbox(self.root, self.receiver)
        self.receiver.send = Mock(side_effect=TimeoutError())
        box.enqueue(self.job)
        box.enqueue(self.job)
        for n in range(1, 13):
            self.assertEqual(box.step(), 0)
            self.assertEqual(box.describe(self.job)["notificationAttempts"], n)
            box = notices.Outbox(self.root, self.receiver, resume=True)
            if n < 12:
                delay = min(3600, 5 * 2 ** (n - 1))
                self.assertEqual(box.step(), delay)
                clock.return_value += delay
        self.assertEqual(box.describe(self.job)["notification"], "failed")
        self.assertIsNone(box.step())
        self.assertEqual(self.receiver.send.call_count, 12)
        for private in [self.key, "private text", URL]:
            self.assertNotIn(private.encode(), box.path.read_bytes())
        with self.assertRaises(ValueError):
            notices.Outbox(self.root, notices.Receiver(URL + "/other", self.key), resume=True)

    @patch("api_notifications.time.time", return_value=100)
    def test_recover_after_interrupted_send(self, clock):
        box = notices.Outbox(self.root, self.receiver)
        self.receiver.send = Mock(side_effect=[KeyboardInterrupt(), None])
        box.enqueue(self.job)
        with self.assertRaises(KeyboardInterrupt):
            box.step()
        box = notices.Outbox(self.root, self.receiver, resume=True)
        self.assertEqual(box.step(), 60)
        clock.return_value += 60
        box.run(drain=True)
        self.assertEqual(box.describe(self.job)["notification"], "sent")
        self.assertEqual(self.receiver.send.call_count, 2)

    @patch("api_notifications.Receiver.send")
    def test_worker_on_failed_render(self, send):
        called = threading.Event()
        send.side_effect = lambda _: called.set()
        job = dict(self.job, state="error")
        ops = api_ops.ApiOps(self.root, webhook_url=URL, webhook_secret=self.key)
        self.addCleanup(ops.close)
        ops.finished(job)
        self.assertTrue(called.wait(5))
        for _ in range(100):
            if ops.describe(job)["notification"] == "sent":
                break
            time.sleep(.01)
        self.assertEqual(ops.describe(job), dict(job, notification="sent", notificationAttempts=1))
        send.assert_called_once_with(dict(id=job["id"], state="error", format="mp4"))
