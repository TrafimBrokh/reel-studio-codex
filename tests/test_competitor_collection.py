"""Verify opt-in Instagram metadata fields without contacting a service."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import ig_scrape
import competitor_images


class Collection(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.handles = self.root / "accounts.md"
        self.handles.write_text("# Examples\n- @sample\n* SAMPLE\n\n+ other.one\n", encoding="utf-8")
        self.out = self.root / "dataset.json"
        api = patch.object(ig_scrape.http.client, "HTTPSConnection")
        self.connection = api.start()
        self.addCleanup(api.stop)

    def cli(self, *args):
        argv = ["ig_scrape.py", "--handles-file", str(self.handles), "--out", str(self.out), *args]
        log = io.StringIO()
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            ig_scrape.main()
        return log.getvalue()

    def test_preview_explicit_handles_and_flags(self):
        output = self.cli("--image-links")
        self.assertIn("No request sent", output)
        self.assertEqual(ig_scrape.read_handles(self.handles), ["sample", "other.one"])
        for args in (["--exec"], ["--execute"], ["sample"]):
            with self.assertRaises(SystemExit):
                self.cli(*args)
        for text in ("", "user\n" * 51, "https://example.invalid", "- name extra", "# Comment"):
            self.handles.write_text(text)
            with self.assertRaises(SystemExit):
                self.cli()
        self.assertFalse(self.out.exists())
        self.connection.assert_not_called()

    def response(self, rows):
        response = io.BytesIO(json.dumps(rows).encode())
        response.status = 200
        self.connection.return_value.getresponse.return_value = response

    def test_default_does_not_request_or_save_image_fields(self):
        self.response([dict(ownerUsername="a", type="Image", displayUrl="https://i.cdninstagram.com/a.jpg")])
        rows = ig_scrape.run_once("test", {}, "1")
        route = self.connection.return_value.request.call_args.args[1]
        self.assertNotIn("displayUrl", route)
        self.assertEqual(tuple(rows[0]), ig_scrape.FIELDS)

    @patch.dict(os.environ, {"APIFY_TOKEN": "mock-only"})
    def test_only_complete_static_rows_saved_for_private_preview(self):
        first = "https://i.cdninstagram.com/a.jpg?signature=test"
        second = "https://i.fbcdn.net/b.jpg"
        slide = dict(type="Image", displayUrl=first, ownerUsername="unneeded-person")
        self.response([
            dict(ownerUsername="sample", type="Image", displayUrl=first),
            dict(ownerUsername="sample", type="Sidecar", childPosts=[slide, dict(slide, displayUrl=second)]),
            dict(ownerUsername="sample", type="Sidecar", childPosts=[slide, dict(slide, type="Video")]),
            dict(ownerUsername="sample", type="Image", displayUrl="https://bad.invalid/photo.jpg"),
            dict(ownerUsername="sample", type="Video", displayUrl=first),
        ])
        args = ["--image-links", "--execute", "--max-usd", "1.25"]
        output = self.cli(*args)
        route = self.connection.return_value.request.call_args.args[1]
        query = parse_qs(urlsplit(route).query)
        self.assertIn("childPosts", query["fields"][0])
        self.assertEqual(query["maxTotalChargeUsd"], ["1.25"])
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        rows = self.out.read_text()
        self.assertNotIn("unneeded-person", rows)
        self.assertNotIn("signature", output)
        self.assertNotIn("mock-only", output + rows + route)
        selected, plan = competitor_images.plan(self.out, [1, 2, 3, 4, 5])
        self.assertEqual(selected, {1: [first], 2: [first, second]})
        self.assertEqual([x["row"] for x in plan["excluded"]], [3, 4, 5])
        self.assertNotIn("signature", str(plan))
        with self.assertRaises(SystemExit):
            self.cli(*args)
        self.connection.assert_called_once()


if __name__ == "__main__":
    unittest.main()
