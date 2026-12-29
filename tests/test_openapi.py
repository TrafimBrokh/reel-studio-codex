"""Check the published schema against the local API and webhook transport."""
import http.client
import json
import re
import secrets
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL / "scripts"))
import hooks
import render_api

SPEC = json.loads((SKILL / "references/render.openapi.json").read_text())
SCHEMAS = SPEC["components"]["schemas"]


class RenderContract(unittest.TestCase):
    def test_internal_links_and_dimensions(self):
        for ref in re.findall(r'"\$ref": "(.*?)"', json.dumps(SPEC)):
            self.assertTrue(ref.startswith("#/components/"))
            obj = SPEC
            for key in ref[2:].split("/"):
                obj = obj[key]
        size = re.compile(SCHEMAS["Submission"]["properties"]["size"]["pattern"])
        for n in range(5000):
            valid = 64 <= n <= 4096 and n % 2 == 0
            self.assertEqual(bool(size.fullmatch(f"{n}x64")), valid, n)
            self.assertEqual(bool(size.fullmatch(f"4096x{n}")), valid, n)

    @patch("hooks.http.client.HTTPSConnection")
    def test_signed_event_matches_contract(self, transport):
        client = transport.return_value
        client.getresponse.return_value.__enter__.return_value.status = 204
        receiver = hooks.Webhook("https://receiver.example/hook", secrets.token_urlsafe(32))
        contract = SPEC["webhooks"]["renderFinished"]["post"]
        for state in ("done", "error"):
            receiver(dict(id=secrets.token_hex(16), format="webm", state=state))
            _, _, body, headers = client.request.call_args.args
            for param in contract["parameters"]:
                self.assertRegex(headers[param["name"]], param["schema"]["pattern"])
            event = json.loads(body)
            self.assertEqual(set(event), set(SCHEMAS["Event"]["required"]))
            self.assertIn(event["event"], SCHEMAS["Event"]["properties"]["event"]["enum"])
            self.assertNotIn("Authorization", headers)

    def test_example_request_over_loopback(self):
        # Keep rendering out of this contract test. The real worker has separate tests.
        with tempfile.TemporaryDirectory() as root:
            project = Path(root) / "demo.json"
            project.write_text(json.dumps({"version": 2, "clips": [
                {"id": "test", "kind": "text", "text": "Test", "track": 0, "at": 0, "duration": 1}
            ]}))
            token = secrets.token_urlsafe(32)
            paths = SPEC["paths"]
            example = paths["/v1/jobs"]["post"]["requestBody"]["content"]["application/json"]["example"]
            binding = example["project"] + "=" + str(project)
            with render_api.RenderServer([binding], Path(root) / "output", token) as server:
                with patch.object(server.renders, "submit"):
                    worker = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
                    worker.start()
                    conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                    try:
                        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
                        conn.request("POST", "/v1/jobs", json.dumps(example), headers)
                        response = conn.getresponse()
                        self.assertEqual(response.status, 202)
                        job = json.load(response)
                        self.assertEqual(set(job), set(SCHEMAS["Job"]["required"]))
                        self.assertRegex(job["id"], SCHEMAS["Id"]["pattern"])
                        self.assertIn(job["state"], SCHEMAS["Job"]["properties"]["state"]["enum"])
                        for template, code in (("/v1/projects", 200), ("/v1/jobs/{id}", 200),
                                               ("/v1/jobs/{id}/result", 409)):
                            conn.request("GET", template.format(**job), headers=headers)
                            response = conn.getresponse()
                            response.read()
                            self.assertEqual(response.status, code)
                            self.assertIn(str(code), paths[template]["get"]["responses"])
                    finally:
                        conn.close()
                        server.shutdown()
                        worker.join()
