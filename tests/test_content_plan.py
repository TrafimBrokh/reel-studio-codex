"""Offline checks for page research, briefing and private calendar output."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import content_plan as planner


class ContentPlan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.page = self.root / "sample product.html"
        self.folder = self.root / "week 1"
        self.args = ["--page", str(self.page), "--out", str(self.folder), "--start", "2027-03-26",
                     "--tz", "Europe/Paris"]
        self.page.write_text("""
        <title>Orbit</title><nav><p>EXCLUDED: login</p></nav>
        <script>EXCLUDED</script><div hidden><p>EXCLUDED</p></div>
        <div aria-hidden="true"><p>EXCLUDED</p></div>
        <h2>Tripod</h2><p>The <strong>camera</strong> mount is optional.</p>
        <p>Offers &amp; conditions apply.</p><p>Offers &amp; conditions apply.</p>
        <footer><p>EXCLUDED</p></footer>""", encoding="utf-8")

    def generate(self, *extra):
        with patch.object(planner.socket, "getaddrinfo", side_effect=AssertionError("unexpected network")), \
                contextlib.redirect_stdout(io.StringIO()):
            planner.main(self.args + list(extra))
        return json.loads((self.folder / "plan.json").read_text(encoding="utf-8"))

    def test_week_and_attribution(self):
        result = self.generate()
        self.assertEqual(result["product"], "Orbit")
        self.assertEqual(result["source"], self.page.name)
        self.assertNotIn("EXCLUDED", str(result))
        evidence = {row["id"]: row["quote"] for row in result["evidence"]}
        self.assertEqual(evidence, {"S1": "The camera mount is optional.", "S2": "Offers & conditions apply."})
        days = result["days"]
        self.assertEqual(len(days), 7)
        self.assertEqual(days[-1]["date"], "2027-04-01")
        self.assertEqual(len({d["hook"] for d in days}), 7)
        for day in days:
            quote = evidence[day["source_id"]]
            self.assertIn(quote, day["caption"])
            self.assertTrue(day["caption"].endswith(day["cta"]))
            shots = day["shots"]
            self.assertEqual(shots[1]["line"], quote)
            self.assertEqual(shots[0]["line"], day["hook"])
            self.assertEqual(shots[-1]["line"], day["cta"])
            self.assertEqual([s["start"] for s in shots] + [day["duration"]], [0] + [s["end"] for s in shots])
        self.assertIn("Tripod", days[0]["angle"])
        self.assertIn("reuse", (self.folder / "plan.md").read_text())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.generate()
        self.assertEqual(result, json.loads((self.folder / "plan.json").read_text()))

    def test_private_calendar_dst_language_and_escaping(self):
        self.page.write_text("<h2>Lens, detail</h2><p>![bad](https://bad.example/) &lt;img&gt;</p>")
        name = "Камера, тест; " + "Я" * 30 + "\r\nBAD:"
        result = self.generate("--lang", "ru", "--product", name)
        self.assertIn("Что умеет", result["days"][0]["hook"])
        md = (self.folder / "plan.md").read_text()
        self.assertNotIn("![bad]", md)
        self.assertNotIn("<img>", md)
        raw = (self.folder / "week.ics").read_bytes()
        self.assertTrue(all(len(line) <= 75 for line in raw.split(b"\r\n")))
        data = raw.decode().replace("\r\n ", "")
        self.assertEqual(data.count("BEGIN:VEVENT"), 7)
        self.assertEqual(data.count("CLASS:PRIVATE"), 7)
        self.assertIn("DTSTART:20270326T170000Z", data)
        self.assertIn("DTSTART:20270328T160000Z", data)
        self.assertIn(r"Камера\, тест\;", data)
        self.assertIn(r"Lens\, detail", data)
        self.assertNotIn("\r\nBAD:", data)
        self.assertNotIn("bad.example", data)

    def test_only_matched_trends_and_no_caption_copy(self):
        trends = self.root / "references.json"
        def item(code, topic, weak=False):
            return {"topics": [topic], "caption": "EXCLUDED", "low_confidence": weak,
                    "url": f"https://www.instagram.com/reel/{code}/"}
        trends.write_text(json.dumps({"recommendations": [
            item("weak", "camera", True), item("wrong", "cameras"), item("valid", "camera"),
            item("no?token", "mount")]}))
        plan = self.generate("--trends", str(trends))
        matches = [day["inspiration"] for day in plan["days"] if "inspiration" in day]
        self.assertEqual(matches, [{"url": "https://www.instagram.com/reel/valid/", "topic": "camera"}])
        self.assertNotIn("EXCLUDED", str(plan))

    def test_override_does_not_make_text_header_evidence(self):
        text = self.page.with_suffix(".txt")
        text.write_text("Acme Ltd\nGreat new camera for pets.")
        self.args[1] = str(text)
        result = self.generate("--product", "New Name")
        self.assertEqual(result["product"], "New Name")
        self.assertEqual([row["selector"] for row in result["evidence"]], ["line 2"])
        self.assertEqual([d["shots"][1]["line"] for d in result["days"]], ["Great new camera for pets."] * 7)
        with self.assertRaises(ValueError):
            planner.extract("Acme Ltd", product="New Name", plain=True)

    def test_html_prefers_product_heading_to_store_name(self):
        self.page.write_text('<meta property="og:site_name" content="Some Store">'
                             '<h1>Acme Spark 2</h1><p>Great new camera for pets.</p>')
        result = self.generate()
        self.assertEqual(result["product"], "Acme Spark 2")
        self.assertNotIn("Some Store", str(result))
        self.assertEqual([row["quote"] for row in result["evidence"]], ["Great new camera for pets."])

    def test_sparse_page_and_local_copy(self):
        with self.assertRaises(ValueError):
            planner.extract("<title>Orbit</title><script>hidden secret</script>")
        product, rows = planner.extract("Orbit\nAn optional stand.", plain=True)
        self.assertEqual((product, rows[0]["selector"]), ("Orbit", "line 2"))
        with self.assertRaises(ValueError):
            planner.read_text(io.BytesIO(b"A" * (planner.LIMIT + 1)))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.generate("--time", "02:30")
        self.assertFalse(self.folder.exists())

    @patch("content_plan.socket.getaddrinfo")
    def test_local_and_mixed_dns_rejected(self, dns):
        for url in ["http://demo.example/", "https://127.0.0.1/", "https://a@demo.example/",
                    "https://demo.example/?key=s", "https://demo.local", "file:///tmp/x"]:
            with self.assertRaises(ValueError):
                planner.fetch(url)
        dns.assert_not_called()
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "224.0.0.1"):
            dns.return_value = [(2, 1, 6, "", (x, 443)) for x in ("8.8.8.8", ip)]
            with patch.object(planner.socket, "socket") as sock, self.assertRaises(ValueError):
                planner.fetch("https://demo.example/")
            sock.assert_not_called()

    @patch("content_plan.ssl.create_default_context")
    @patch("content_plan.socket.socket")
    @patch("content_plan.socket.getaddrinfo")
    def test_dns_pinned_with_hostname_tls(self, dns, sock, context):
        dns.return_value = [(2, 1, 6, "", ("8.8.8.8", 443))]
        client = planner.PublicPage("demo.example", timeout=10)
        client.connect()
        dns.assert_called_once()
        raw = sock.return_value.__enter__.return_value
        raw.connect.assert_called_once_with(("8.8.8.8", 443))
        context.return_value.wrap_socket.assert_called_once_with(raw, server_hostname="demo.example")
        client.close()

    @patch("content_plan.PublicPage")
    def test_direct_page_only(self, transport):
        client = transport.return_value
        reply = client.getresponse.return_value.__enter__.return_value
        reply.status = 302
        with self.assertRaises(ValueError):
            planner.fetch("https://demo.example/p")
        client.request.assert_called_once()
        reply.read.assert_not_called()
        reply.status = 200
        reply.headers.get_content_type.return_value = "text/html"
        reply.read.return_value = b"<h1>Orbit</h1><p>Optional stand.</p>"
        self.assertEqual(planner.fetch("https://demo.example/p"), reply.read.return_value.decode())
