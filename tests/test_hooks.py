"""Exercise webhook delivery with a simulated HTTPS transport only."""
import hmac
import json
import os
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import hooks


class Hooks(unittest.TestCase):
    def setUp(self):
        self.key = secrets.token_urlsafe(32)
        self.endpoint = "https://receiver.example:8443/render"
        self.job = {"id": secrets.token_hex(16), "state": "done", "format": "webm",
                    "project": "private name", "error": "private logs", "path": "unused path"}

    def test_operator_configuration(self):
        for bad in ["http://receiver.example", "https://u:p@receiver.example/", "",
                    self.endpoint+"?token=forbidden", self.endpoint+"#fragment", self.endpoint+"\n"]:
            with self.assertRaises(ValueError):
                hooks.Webhook(bad, self.key)
        with self.assertRaises(ValueError):
            hooks.Webhook(self.endpoint, "short")
        env = dict(REEL_WEBHOOK_SECRET=self.key, REEL_API_TOKEN=self.key, REEL_WEBHOOK_URL=self.endpoint)
        with patch.dict(os.environ, env):
            with self.assertRaises(ValueError):
                hooks.configured()

    @patch("hooks.http.client.HTTPSConnection")
    def test_signed_payload_omits_private_fields(self, transport):
        client = transport.return_value
        client.getresponse.return_value.__enter__.return_value.status = 204
        hooks.Webhook(self.endpoint, self.key)(self.job)
        transport.assert_called_once_with("receiver.example", 8443, timeout=5)
        method, path, body, headers = client.request.call_args.args
        self.assertEqual((method, path), ("POST", "/render"))
        self.assertEqual(json.loads(body), {"event": "render.done", "id": self.job["id"], "format": "webm"})
        signed = headers["X-Reel-Timestamp"].encode() + b"." + body
        signature = "sha256=" + hmac.new(self.key.encode(), signed, "sha256").hexdigest()
        self.assertTrue(hmac.compare_digest(headers["X-Reel-Signature"], signature))
        self.assertNotIn(self.key, str(client.request.call_args))
        client.close.assert_called_once()

    @patch("hooks.http.client.HTTPSConnection")
    def test_no_redirect_or_failed_render_on_callback_error(self, transport):
        client = transport.return_value
        client.getresponse.return_value.__enter__.return_value.status = 307
        with tempfile.TemporaryDirectory() as root:
            project = Path(root)/"input.json"
            project.write_text(json.dumps({"version": 2, "clips": [
                {"id": "test", "kind": "text", "text": "Test", "track": 0, "at": 0, "duration": 1}
            ]}))
            def stand_in(data, folder, out, **options):
                out.mkdir()
                (out/"export.mp4").write_bytes(b"fixture")

            with patch.object(hooks.render_api.timeline, "render", side_effect=stand_in):
                with hooks.render_api.RenderServer(["demo="+str(project)], Path(root)/"out",
                        secrets.token_urlsafe(32), notify=hooks.Webhook(self.endpoint, self.key)) as server:
                    key = server.submit({"project": "demo"})["id"]
                self.assertEqual(server.jobs[key]["state"], "done")
                self.assertEqual(server.jobs[key]["notification"], "failed")
                client.request.assert_called_once()
                client.close.assert_called_once()

    @patch("hooks.http.client.HTTPSConnection")
    def test_receiver_timeout(self, transport):
        client = transport.return_value
        client.getresponse.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            hooks.Webhook(self.endpoint, self.key)(dict(self.job, state="error"))
        body = client.request.call_args.args[2]
        self.assertEqual(json.loads(body)["event"], "render.error")
        client.close.assert_called_once()
