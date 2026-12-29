"""Offline CLI and wire format checks for Notion."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import notion

PAGE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
TOKEN = "fixture-only-token"


class NotionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {"REEL_NOTION_TOKEN": TOKEN})
        env.start()
        self.addCleanup(env.stop)
        transport = patch("notion.http.client.HTTPSConnection")
        self.connect = transport.start()
        self.addCleanup(transport.stop)
        self.conn = self.connect.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.brief = self.root / "one brief.md"
        self.brief.write_text("Demo script", encoding="utf-8")

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as out:
            notion.main(list(map(str, args)))
        self.assertNotIn(TOKEN, out.getvalue())
        return json.loads(out.getvalue())

    def error(self, *args):
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as exc:
            self.cli(*args)
        self.assertEqual(exc.exception.code, 2)
        self.assertNotIn(TOKEN, err.getvalue())
        return err.getvalue()

    def test_preview_offline_and_explicit_permission(self):
        os.environ.pop("REEL_NOTION_TOKEN")
        for args in [("search", "Launch"), ("read", PAGE),
                     ("create", PAGE, "--title", "Draft", "--brief", self.brief),
                     ("append", PAGE, "--title", "Draft", "--brief", self.brief)]:
            self.assertTrue(self.cli(*args)["preview"])
        self.assertIn("REEL_NOTION_TOKEN", self.error("read", PAGE, "--allow-read"))
        self.error("read", PAGE, "--allow")
        self.error("search", " ", "--allow-read")
        self.error("read", "https://example.org", "--allow-read")
        self.error("read", PAGE, "--limit", 101, "--allow-read")
        self.error("append", PAGE, "--title", "Draft")
        self.connect.assert_not_called()

    def test_search_only_page_titles(self):
        page = {"object": "page", "id": PAGE, "properties": {
            "Name": {"type": "title", "title": [{"plain_text": "День "}, {"plain_text": "1"}]},
            "Notes": {"type": "rich_text", "rich_text": [{"plain_text": "private"}]}}}
        self.response.read.return_value = notion.encode({
            "object": "list", "results": [page, {"object": "data_source"}, dict(page, in_trash=True)],
            "next_cursor": OTHER})
        result = self.cli("search", "День", "--limit", 5, "--allow-read")
        self.assertEqual(result, {"results": [{"id": PAGE, "title": "День 1"}], "next_cursor": OTHER})
        self.connect.assert_called_once_with("api.notion.com", timeout=30)
        args, kwargs = self.conn.request.call_args
        self.assertEqual(args, ("POST", "/v1/search"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer " + TOKEN)
        self.assertEqual(kwargs["headers"]["Notion-Version"], "2026-12-01")
        self.assertEqual(json.loads(kwargs["body"]), {
            "query": "День", "page_size": 5, "filter": {"property": "object", "value": "page"}})

    def test_read_scoped_to_one_page_of_children(self):
        self.response.read.return_value = notion.encode({"object": "list", "results": [
            {"id": OTHER, "type": "to_do", "has_children": True, "to_do": {
                "checked": True, "rich_text": [{"plain_text": "Cut", "href": "private-link"}]}}]})
        result = self.cli("read", PAGE.replace("-", ""), "--cursor", "a+/=", "--allow-read")
        self.assertEqual(result["results"], [{"id": OTHER, "type": "to_do", "text": "Cut",
                                             "checked": True, "has_children": True}])
        self.assertEqual(self.conn.request.call_args.args,
                         ("GET", f"/v1/blocks/{PAGE}/children?page_size=25&start_cursor=a%2B%2F%3D"))
        self.connect.assert_called_once()

    def test_create_sends_only_reviewed_text_and_numeric_project_data(self):
        project = self.root / "edit.json"
        project.write_bytes(notion.encode({"version": 2, "fps": 25, "name": "private",
            "clips": [{"path": "private.mov", "at": 1.0, "duration": .043},
                      {"text": "private", "at": 0.1, "duration": .1}]}))
        text = "🍎" * 1001 + " demo"
        self.brief.write_text(text, encoding="utf-8")
        args = ("create", PAGE, "--title", "Week", "--brief", self.brief, "--project", project)
        preview = self.cli(*args)
        self.assertNotIn("private", str(preview))
        summary, body = preview["payload"]["children"]
        self.assertIn("25 fps · 1.040 s", summary["paragraph"]["rich_text"][0]["text"]["content"])
        spans = body["paragraph"]["rich_text"]
        self.assertEqual(len(spans), 2)
        self.assertEqual("".join(s["text"]["content"] for s in spans), text)
        self.response.read.return_value = notion.encode({"object": "page", "id": OTHER})
        result = self.cli(*args, "--allow-write", preview["preview_id"])
        self.assertEqual(result, {"created_page": OTHER, "parent": PAGE})
        self.assertEqual(self.conn.request.call_args.args, ("POST", "/v1/pages"))
        sent = json.loads(self.conn.request.call_args.kwargs["body"])
        self.assertEqual(sent, preview["payload"])
        self.assertEqual(sent["parent"]["page_id"], PAGE)
        self.assertEqual(sent["properties"]["title"]["title"][0]["text"]["content"], "Week")

    def test_approval_is_specific_to_action_destination_and_content(self):
        opts = ("--title", "Work", "--brief", self.brief)
        approve = ("--allow-write", self.cli("append", PAGE, *opts)["preview_id"])
        self.error("append", OTHER, *opts, *approve)
        self.error("create", PAGE, *opts, *approve)
        self.brief.write_text("Changed", encoding="utf-8")
        self.error("append", PAGE, *opts, *approve)
        self.brief.write_text("a" * 999 + TOKEN, encoding="utf-8")
        self.error("append", PAGE, *opts)
        self.brief.write_text("x" * 100001, encoding="utf-8")
        self.error("append", PAGE, *opts)
        self.connect.assert_not_called()

    def test_weekly_plan_and_append_confirmation(self):
        plan = self.root / "plan.json"
        plan.write_bytes(notion.encode({"product": "Demo", "platform": "Reels", "timezone": "UTC",
            "source": "private", "days": [{"date": "2027-01-04", "time": "17:00", "angle": "Intro",
            "hook": "A test", "caption": "Try it", "metric": "Views", "shots": ["private"]}]}))
        args = ("append", PAGE, "--title", "Plan", "--calendar", plan)
        preview = self.cli(*args)
        self.assertNotIn("private", str(preview))
        self.assertIn("2027-01-04 · 17:00 · Intro", str(preview))
        blocks = [{"object": "block", "id": str(i)} for i in range(6)]
        self.response.read.return_value = notion.encode({"object": "list", "results": blocks})
        result = self.cli(*args, "--allow-write", preview["preview_id"])
        self.assertEqual(len(result["appended_blocks"]), 6)
        self.assertEqual(self.conn.request.call_args.args, ("PATCH", f"/v1/blocks/{PAGE}/children"))
        self.response.read.return_value = notion.encode({"object": "list", "results": blocks[:1]})
        self.assertIn("Unconfirmed", self.error(*args, "--allow-write", preview["preview_id"]))

    def test_seven_day_planner_preserves_caption_without_duplicate_hook(self):
        plan = self.root / "plan.json"
        days = [{"date": f"2027-01-0{i}", "time": "17:00", "angle": "Intro",
                 "hook": "Пример", "caption": "Пример\nОписание", "metric": "Views"}
                for i in range(1, 8)]
        plan.write_bytes(notion.encode({"product": "Demo", "platform": "Reels", "timezone": "UTC",
                                        "days": days, "language": "ru"}))
        preview = self.cli("create", PAGE, "--title", "Week", "--calendar", plan)
        children = preview["payload"]["children"]
        self.assertEqual(len(children), 22)
        self.assertEqual(str(children).count("Пример"), 7)
        self.assertEqual(str(children).count("Метрика"), 7)
        self.connect.assert_not_called()

    def test_errors_hide_server_data_and_never_redirect_or_retry(self):
        self.response.read.return_value = TOKEN.encode()
        self.response.status = 302
        self.assertIn("302", self.error("read", PAGE, "--allow-read"))
        self.response.status = 429
        self.response.getheader.return_value = "12"
        self.assertIn("12 seconds", self.error("search", "Test", "--allow-read"))
        self.conn.request.side_effect = OSError(TOKEN)
        self.assertIn("Unconfirmed", self.error("read", PAGE, "--allow-read"))
        self.assertEqual(self.connect.call_count, 3)
        self.assertEqual(self.conn.close.call_count, 3)
