"""Loopback integration tests using synthetic media and an ephemeral bearer token."""
import base64
import http.client
import io
import json
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

SKILL = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL / "scripts"))
import video_api


def frame(mark=False):
    image = Image.new("RGB", (160, 160), "navy")
    if mark:
        ImageDraw.Draw(image).rectangle((35, 95, 125, 125), outline="red", width=4)
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


class VideoAPI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "API tests"
        self.token = secrets.token_urlsafe(32)
        self.server = video_api.VideoServer(self.root, self.token)
        worker = threading.Thread(target=self.server.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def call(self, path, body=None, kind="application/json", headers=None, auth=True):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        head = {"Content-Type": kind}
        if auth:
            head["Authorization"] = "Bearer " + self.token
        head.update(headers or {})
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        try:
            conn.request("GET" if body is None else "POST", path, body, head)
            response = conn.getresponse()
            raw = response.read()
            self.assertNotIn(str(self.root).encode(), raw)
            self.assertNotIn(self.token.encode(), raw)
            if response.getheader("Content-Type") == "application/json":
                raw = json.loads(raw)
            return response.status, raw
        finally:
            conn.close()

    def completed(self, job):
        for _ in range(500):
            code, state = self.call("/v1/videos/" + job["id"])
            self.assertEqual(code, 200)
            if state["state"] in ("done", "error"):
                self.assertEqual(state["state"], "done")
                self.assertEqual(state["progress"], 1)
                return state
            time.sleep(.05)
        self.fail("Render stalled")

    def test_auth_validation_and_no_arbitrary_inputs(self):
        with self.assertRaises(ValueError):
            video_api.VideoServer(self.root / "other", "weak")
        with self.assertRaises(FileExistsError):
            video_api.VideoServer(self.root, self.token)
        self.assertEqual(self.call("/v1/media", frame(), "image/png", auth=False)[0], 401)
        self.assertEqual(self.call("/v1/media", headers={"Origin": "null"})[0], 403)
        self.assertEqual(self.call("/v1/media", headers={"Host": "invalid.local"})[0], 403)
        self.assertEqual(self.call("/v1/videos/../private")[0], 404)
        self.assertEqual(self.call("/v1/media", b"#EXTM3U\nhttps://example.invalid", "video/mp4")[0], 400)
        self.assertEqual(self.call("/v1/media", b"x", "application/octet-stream")[0], 415)
        self.assertEqual(self.call("/v1/media", b"x", "image/png",
                                   {"Content-Length": "999999999"})[0], 413)
        self.assertEqual(self.call("/v1/videos", b"{}", headers={"Transfer-Encoding": "chunked"})[0], 400)
        self.assertFalse(list((self.root / "media").iterdir()))
        for body in [[], {}, {"media": [], "prompt": "Square"}, {"media": [["x"]], "prompt": "A"},
                     {"media": ["https://example.invalid"], "prompt": "Square"},
                     {"media": [str(self.root)], "prompt": "Square"}]:
            self.assertEqual(self.call("/v1/videos", body)[0], 400)
        self.assertFalse(self.server.jobs)

    def test_raw_upload_and_untrusted_options(self):
        code, asset = self.call("/v1/media", frame(), "image/png")
        self.assertEqual(code, 201)
        self.assertRegex(asset["id"], "^[a-f0-9]{32}$")
        data = {"media": [asset["id"]], "prompt": "Square"}
        for extra in [{"out": "export"}, {"url": "https://example.invalid"}, {"model": "other"},
                      {"command": "ls"}, {"format": "../x"}, {"prompt": " "}, {"size": "37x97"}]:
            self.assertEqual(self.call("/v1/videos", dict(data, **extra))[0], 400)
        path = self.server.media[asset["id"]]
        path.unlink()
        path.symlink_to(Path(__file__).resolve())
        self.assertEqual(self.call("/v1/videos", data)[0], 400)
        self.assertFalse(self.server.jobs)
        self.assertEqual(self.call("/v1/media", b"1\n00:00:00,000 --> 00:00:01,000\nHello\n",
                                   "application/x-subrip")[0], 201)

    def test_missing_source_and_unfinished_result(self):
        # Hold the only worker to deterministically exercise queueing and failure.
        gate = threading.Event()
        self.server.worker.submit(gate.wait, 8)
        try:
            code, source = self.call("/v1/media", frame(), "image/png")
            self.assertEqual(code, 201)
            code, job = self.call("/v1/videos", {"prompt": "Square", "media": [source["id"]]})
            self.assertEqual(code, 202)
            path = "/v1/videos/" + job["id"]
            self.assertEqual(self.call(path + "/result")[0], 409)
            self.server.media[source["id"]].unlink()
        finally:
            gate.set()
        self.server.worker.submit(lambda: None).result(timeout=5)
        self.assertEqual(self.call(path)[1]["state"], "error")
        self.assertEqual(self.call(path + "/result")[0], 409)
        self.assertEqual(self.call(path + ".log")[0], 404)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_still_and_subtitles_to_webm(self):
        code, source = self.call("/v1/media", frame(), "image/png")
        self.assertEqual(code, 201)
        code, subtitles = self.call("/v1/media", b"1\n00:00:00,000 --> 00:00:00,200\nHello\n",
                                    "application/x-subrip")
        self.assertEqual(code, 201)
        code, job = self.call("/v1/videos", {"prompt": "Square, 0.2 seconds",
                                             "media": [source["id"], subtitles["id"]],
                                             "size": "160x160", "format": "webm"})
        self.assertEqual(code, 202, job)
        project = self.call(job["project"])[1]
        self.assertEqual([c["text"] for c in project["clips"] if c.get("caption")], ["Hello"])
        done = self.completed(job)
        code, movie = self.call(done["result"])
        self.assertEqual(code, 200)
        self.assertEqual(movie[:4], b"\x1aE\xdf\xa3")

    def test_contract(self):
        spec = json.loads((SKILL / "references/video.openapi.json").read_text())
        self.assertEqual(set(spec["paths"]["/v1/media"]["post"]["requestBody"]["content"]),
                         set(video_api.TYPES))
        for ref in re.findall(r'"\$ref": "(.*?)"', json.dumps(spec)):
            self.assertTrue(ref.startswith("#/components/"))
            obj = spec
            for key in ref[2:].split("/"):
                obj = obj[key]

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_upload_render_revise_and_download(self):
        source = self.root.parent / "test source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=160x160:r=30:d=1",
                        "-c:v", "libx264", "-threads", "1", str(source)], check=True)
        code, asset = self.call("/v1/media", source.read_bytes(), "video/mp4")
        self.assertEqual(code, 201)
        code, job = self.call("/v1/videos", {"prompt": 'Квадрат, 1 секунда, заголовок «Привет», без звука',
                                             "media": [asset["id"]], "size": "160x160"})
        self.assertEqual(code, 202, job)
        code, original = self.call(job["project"])
        self.assertEqual(code, 200)
        self.assertEqual(original["version"], 2)
        self.assertEqual(original["width"], 160)
        self.assertIn("Привет", [c.get("text") for c in original["clips"]])
        self.assertEqual(original["clips"][0]["path"], "media/" + asset["id"] + ".mp4")
        self.assertEqual(original, json.loads((self.root / (job["id"] + ".json")).read_text()))
        done = self.completed(job)
        self.assertEqual(self.call(done["result"], auth=False)[0], 401)
        code, movie = self.call(done["result"])
        self.assertEqual(code, 200)
        self.assertEqual(movie[4:8], b"ftyp")
        endpoint = "/v1/videos/" + job["id"] + "/revisions"
        self.assertEqual(self.call(endpoint, {"notes": [{"screenshot": "../x", "prompt": "blur"}]})[0], 400)
        note = {"screenshot": base64.b64encode(frame(True)).decode(), "prompt": 'Add text "SALE"'}
        code, revised = self.call(endpoint, {"notes": [note]})
        self.assertEqual(code, 202, revised)
        self.assertEqual(revised["parent"], job["id"])
        self.assertNotEqual(job["id"], revised["id"])
        self.assertEqual(self.call(revised["project"])[1]["clips"][-1]["text"], "SALE")
        self.assertEqual(self.call(job["project"])[1], original)
        updated = self.completed(revised)
        self.assertNotEqual(movie, self.call(updated["result"])[1])
        self.assertEqual((self.root / job["id"] / "export.mp4").read_bytes(), movie)
