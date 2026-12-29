"""Exercise the API on a temporary loopback port using only generated media."""
import http.client
import json
import secrets
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import render_api


class TestRenderAPI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root/"Private file.json"
        self.project.write_text(json.dumps({
            "version": 2, "width": 160, "height": 90, "name": "Private",
            "clips": [{"id": "text", "track": 0, "kind": "text", "text": "Test",
                       "at": 0, "duration": .2, "fontSize": 20}]
        }))
        self.token = secrets.token_urlsafe(32)
        self.binding = "demo="+str(self.project)
        self.server = render_api.RenderServer([self.binding], self.root/"jobs", self.token)
        worker = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def call(self, endpoint="/v1/jobs", payload=None, headers=None, auth=True):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=4)
        head = {"Content-Type": "application/json"}
        if auth:
            head["Authorization"] = "Bearer " + self.token
        head.update(headers or {})
        body = json.dumps(payload).encode() if payload is not None else None
        try:
            conn.request("POST" if body else "GET", endpoint, body=body, headers=head)
            response = conn.getresponse()
            raw = response.read()
            self.assertNotIn(str(self.root).encode(), raw)
            self.assertNotIn(self.token.encode(), raw)
            data = json.loads(raw) if response.getheader("Content-Type") == "application/json" else raw
            return response.status, data
        finally:
            conn.close()

    def await_state(self, path):
        for _ in range(400):
            code, data = self.call(path)
            self.assertEqual(code, 200)
            if data["state"] in ("done", "error"):
                return data
            time.sleep(.05)
        self.fail("Render stalled")

    def test_registration_and_access(self):
        with self.assertRaises(ValueError):
            render_api.register([self.binding, self.binding])
        with self.assertRaises(ValueError):
            render_api.RenderServer([self.binding], self.root/"unused", "bad")
        self.assertEqual(self.call("/v1/projects"), (200, {"projects": ["demo"]}))
        self.assertEqual(self.call("/v1/projects", auth=False)[0], 401)
        self.assertEqual(self.call(headers={"Host": "invalid.local"})[0], 403)
        self.assertEqual(self.call(headers={"Origin": "null"})[0], 403)
        self.assertEqual(self.call("/v1/jobs/../Private.json")[0], 404)
        for obj in [[], {}, {"project": str(self.project)}, {"project": "demo", "size": "30x180"},
                    {"project": "demo", "out": "elsewhere"}, {"project": "demo", "duck": "false"},
                    {"project": "demo", "url": "unregistered"}, {"project": "demo", "format": []}]:
            self.assertEqual(self.call(payload=obj)[0], 400)
        self.assertFalse(self.server.jobs)

    def test_render_error_is_private(self):
        with patch.object(render_api.timeline, "render", side_effect=ValueError(str(self.project))):
            code, job = self.call(payload={"project": "demo"})
            self.assertEqual(code, 202)
            path = "/v1/jobs/" + job["id"]
            self.assertEqual(self.await_state(path)["state"], "error")
            self.assertEqual(self.call(path + "/result")[0], 409)
            self.assertEqual((self.server.root/(job["id"]+".log")).read_text(), str(self.project))

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_render_and_download(self):
        self.project.write_text("{}")  # The registered edit is frozen for this API session.
        code, job = self.call(payload={"project": "demo", "format": "mp4", "size": "160x90"})
        self.assertEqual(code, 202)
        path = "/v1/jobs/" + job["id"]
        result = self.await_state(path)
        self.assertEqual(result["state"], "done")
        self.assertEqual(self.call(result["result"], auth=False)[0], 401)
        self.assertEqual(self.call(path + "/project.json")[0], 404)
        code, video = self.call(result["result"])
        self.assertEqual(code, 200)
        self.assertEqual(video[4:8], b"ftyp")
        self.assertEqual(video, (self.server.root/job["id"]/"export.mp4").read_bytes())
