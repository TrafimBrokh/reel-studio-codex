"""Exercise browser-style uploads against the private Mac worker."""
import http.client
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"plugins/reel-studio/skills/edit/scripts"))
import mobile_server as m


class Mobile(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.key = secrets.token_urlsafe(27)
        self.server = m.MobileServer(ROOT/"mobile", self.root/"private", self.key)
        thread = threading.Thread(target=self.server.serve_forever, args=(.03,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.name = "Вид с моря.mp4"
        self.data = {"version": 2, "fps": 25, "width": 128, "height": 128, "clips": [
            {"id": "v0", "track": 0, "kind": "video", "path": self.name, "at": 0,
             "duration": .16, "mask": "circle", "effect": "warm"}]}

    def call(self, endpoint, expected=200, payload=None, auth=True):
        headers = {"Content-Type": "multipart/form-data; boundary=example", "Origin": self.server.origin}
        if auth:
            headers["Authorization"] = "Bearer " + self.key
        conn = http.client.HTTPConnection(self.server.host, timeout=30)
        try:
            conn.request("GET" if payload is None else "POST", endpoint, payload, headers)
            reply = conn.getresponse()
            body = reply.read()
            self.assertEqual(expected, reply.status, body[:100])
            return json.loads(body) if reply.getheader("Content-Type") == "application/json" else body
        finally:
            conn.close()

    def upload(self, content, op="render", expected=202):
        values = [("operation", op), ("project", json.dumps(self.data)), ("source", "v0")]
        form = b"".join((f'--example\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'
                         f'{v}\r\n').encode() for k, v in values)
        form += (f'--example\r\nContent-Disposition: form-data; name="files"; filename="{self.name}"'
                 '\r\nContent-Type: video/mp4\r\n\r\n').encode() + content + b"\r\n--example--\r\n"
        return self.call(m.JOBS, expected, form)

    def complete(self, job):
        route = m.JOBS + "/" + job["id"]
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            time.sleep(.1)
            state = self.call(route)
            self.assertNotEqual(state["state"], "failed")
            if state["state"] == "done":
                self.assertEqual(state["progress"], 100)
                return self.call(route+"/result")
        self.fail("worker did not finish")

    def test_mobile_render(self):
        source = self.root/"clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=128x128:d=0.2",
                        "-c:v", "libx264", str(source)], check=True)
        data = self.complete(self.upload(source.read_bytes()))
        self.assertIn(b"ftyp", data[:24])
        self.assertIn(b"Reel Studio", self.call("/", auth=False))

    def test_caption_source_times(self):
        def transcribe(args, **kw):
            self.assertEqual(Path(args[3]).read_bytes(), b"private recording")
            Path(args[-1]).write_text("1\n00:00:00,052 --> 00:00:01,245\nTest one.\n")
        with patch.object(m.subprocess, "run", side_effect=transcribe):
            data = self.complete(self.upload(b"private recording", "captions"))
        self.assertEqual(data, {"segments": [{"start": .052, "end": 1.245, "text": "Test one."}]})

    def test_only_uploads(self):
        self.call(m.JOBS, 401, b"ignored", False)
        self.call("/private/clip.mp4", 404)
        self.data["clips"][0]["path"] = "../raw.mp4"
        observed = []
        deliver = m.Handler.deliver

        def capture(handler, code, payload):
            observed.append(list(handler.server.root.iterdir()))
            return deliver(handler, code, payload)

        with patch.object(m.Handler, "deliver", capture):
            self.upload(b"no", expected=400)
            self.name = "../raw.mp4"
            self.upload(b"no", expected=400)
        self.assertEqual(observed, [[], []])
        self.assertEqual(list(self.server.root.iterdir()), [])

    def test_existing_job_survives_directory_collision(self):
        existing = self.server.root/("a"*32)
        existing.mkdir()
        marker = existing/"status.json"
        marker.write_bytes(b"existing")
        with patch.object(m.secrets, "token_hex", return_value=existing.name):
            self.upload(b"no", expected=400)
        self.assertEqual(marker.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
