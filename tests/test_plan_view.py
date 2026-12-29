"""Verify offline plan display and static sharing without serving or uploading."""
import base64
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import content_plan
from plan_view import tree


URL = "https://example.org/plans/viewer.html"
MOCK_DOM = """
const location = {hash: process.argv[1]};
const document = {
  documentElement: {},
  body: {replaceChildren(el){ this.tree = el; }},
  createElement(tag){ return {tag, children: [], append(el){this.children.push(el);}, addEventListener(){}}; },
  createTextNode(value){ return value; }
};
process.on("beforeExit", () => console.log(JSON.stringify(document)));
"""


class PlanView(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "plan folder"
        self.page = self.root / "private filename.txt"
        self.page.write_text('Кофе <script>alert(1)</script>\nПроба </title><img src=x> & "Кофе"')
        self.data = self.root / "examples.json"
        self.data.write_text(json.dumps({"recommendations": [
            {"topics": ["кофе"], "low_confidence": False, "caption": "private text",
             "url": "https://www.instagram.com/reel/demo/"}]}))

    def generate(self, *args):
        report = io.StringIO()
        with patch("content_plan.socket.getaddrinfo", side_effect=AssertionError), contextlib.redirect_stdout(report):
            content_plan.main(["--page", str(self.page), "--out", str(self.out), "--lang", "ru",
                               "--trends", str(self.data), *args])
        return json.loads(report.getvalue())

    def test_self_contained_default(self):
        result = self.generate()
        self.assertEqual(result["open"], (self.out / "plan.html").resolve().as_uri())
        self.assertFalse(result["published"])
        self.assertFalse((self.out / "viewer.html").exists())
        html = (self.out / "plan.html").read_text()
        self.assertIn('lang="ru"', html)
        self.assertEqual(html.count('<article id="day-'), 7)
        self.assertEqual(html.count('href="#day-'), 7)
        self.assertEqual(html.count("<li>"), 28)
        self.assertIn("noopener noreferrer", html)
        self.assertIn("&lt;img", html)
        self.assertIn("https://www.instagram.com/reel/demo/", html)
        for token in ("<script", "<img", "private text", self.page.name):
            self.assertNotIn(token, html)

    def test_link_round_trip_and_generic_viewer(self):
        result = self.generate("--viewer-url", URL)
        link = Path(result["share_link_file"]).read_text().strip()
        self.assertTrue(link.startswith(URL + "#v1."))
        raw = base64.urlsafe_b64decode(urlsplit(link).fragment[3:] + "===")
        lang, layout = json.loads(zlib.decompress(raw))
        self.assertEqual(lang, "ru")
        plan = json.loads((self.out / "plan.json").read_text())
        self.assertEqual(layout, json.loads(json.dumps(tree(plan))))
        self.assertNotIn(self.page.name, str(layout))
        viewer = (self.out / "viewer.html").read_text()
        self.assertNotIn("Кофе", viewer)
        self.assertNotIn(link, viewer)
        script = re.search(r"<script>(.*?)</script>", viewer, re.S)[1]
        digest = base64.b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", viewer)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_decoder_and_untrusted_fragments(self):
        if subprocess.check_output(["node", "-p", "typeof DecompressionStream"], text=True).strip() != "function":
            self.skipTest("Node has no DecompressionStream")
        self.generate("--viewer-url", URL)
        viewer = (self.out / "viewer.html").read_text()
        script = re.search(r"<script>(.*?)</script>", viewer, re.S)[1]

        def display(fragment):
            output = subprocess.check_output(["node", "-e", MOCK_DOM + script, "#" + fragment],
                                             timeout=8, text=True)
            return json.loads(output)

        link = (self.out / "share-link.txt").read_text().strip()
        content = display(urlsplit(link).fragment)
        self.assertEqual(content["documentElement"]["lang"], "ru")
        rendered = str(content["body"]["tree"])
        self.assertEqual(rendered.count("'tag': 'article'"), 7)
        self.assertIn("https://www.instagram.com/reel/demo/", rendered)
        self.assertNotIn("'tag': 'script'", rendered)
        for item in [["script", "x"], ["link", "javascript:alert(1)", "bad"]]:
            payload = json.dumps(["en", ["main", item]]).encode()
            fragment = "v1." + base64.urlsafe_b64encode(zlib.compress(payload)).decode().rstrip("=")
            self.assertIn("Cannot open", display(fragment)["body"]["textContent"])

    def test_invalid_destinations_leave_no_output(self):
        for value in (URL + "?key=x", URL + "#data", "http://example.org/viewer.html",
                      "https://a@example.org/viewer.html", "file:///tmp/viewer.html"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.generate("--viewer-url", value)
            self.assertFalse(self.out.exists())
