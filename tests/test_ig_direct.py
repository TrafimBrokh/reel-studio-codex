import io
import json
import os
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import ig_direct as direct


class Direct(unittest.TestCase):
    def setUp(self):
        self.target = ("123", "thread+1=", "m/1==", "456")
        self.draft = "Спасибо!\n"
        self.confirm = direct.reply(*self.target, self.draft)["confirmation"]
        self.thread = {"id": "thread+1=", "messages": {"data": [{"id": "m/1=="}]}}
        self.incoming = {"id": "m/1==", "from": {"id": "456", "username": "contact"},
                         "to": {"data": [{"id": "123"}]}, "message": "secret text",
                         "created_time": (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()}

    def send(self):
        return direct.reply(*self.target, self.draft, "456", self.confirm)

    @patch.object(direct, "request")
    def test_preview_cli_offline_hides_private_data(self, api):
        out = io.StringIO()
        with patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(self.draft.encode()))), redirect_stdout(out):
            direct.main(["reply", *self.target])
        preview = json.loads(out.getvalue())
        self.assertEqual(preview["confirmation"], self.confirm)
        self.assertTrue(preview["dry_run"])
        self.assertNotIn("Спасибо", out.getvalue())
        self.assertTrue(direct.listing("123")["dry_run"])
        self.assertTrue(direct.listing(*self.target[:2])["dry_run"])
        api.assert_not_called()

    @patch.object(direct.time, "sleep")
    @patch.object(direct, "request")
    def test_inbox_and_messages(self, api, sleep):
        api.side_effect = [
            {"data": [{"id": "thread+1=", "updated_time": "1730000000", "message": "secret"}],
             "paging": {"next": "https://example.com/secret"}},
            self.thread, self.incoming, self.thread, self.incoming]
        inbox = direct.listing("123", fetch=True)
        self.assertEqual(inbox["conversations"][0]["conversation"], "thread+1=")
        self.assertNotIn("secret", str(inbox))
        hidden = direct.listing(*self.target[:2], fetch=True)
        self.assertNotIn("secret", str(hidden))
        self.assertNotIn("username", str(hidden))
        self.assertNotIn(",message", api.call_args.args[0])
        public = direct.listing(*self.target[:2], fetch=True, private=True)
        self.assertEqual(public["messages"][0]["text"], "secret text")
        self.assertEqual(public["messages"][0]["contact_id"], "456")
        self.assertIn(",message", api.call_args.args[0])

    @patch.object(direct, "request")
    def test_changed_draft_or_target_and_incomplete_confirmation_fail_offline(self, api):
        for recipient, digest in [(None, self.confirm), ("456", None), ("789", self.confirm),
                                  ("456", "wrong")]:
            with self.assertRaises(ValueError):
                direct.reply(*self.target, self.draft, recipient, digest)
        for draft in (self.draft.rstrip(), " ", "я" * 501):
            with self.assertRaises(ValueError):
                direct.reply(*self.target, draft, "456", self.confirm)
        for target in [("123", "other", "m/1==", "456"), ("123", "../me", "m", "456"),
                       ("123", "thread+1=", "m/2==", "456"), ("123", "thread+1=", "m/1==", "123")]:
            with self.assertRaises(ValueError):
                direct.reply(*target, self.draft, "456", self.confirm)
        api.assert_not_called()

    @patch.object(direct, "request")
    def test_missing_stale_or_unowned_thread_stops_before_details(self, api):
        for thread in [{"id": "thread+1=", "messages": {"data": []}},
                       dict(self.thread, is_owner=False), dict(self.thread, id="other"),
                       dict(self.thread, messages={"data": [{"id": "new"}, {"id": "m/1=="}]})]:
            api.reset_mock()
            api.return_value = thread
            with self.assertRaises(ValueError):
                self.send()
            api.assert_called_once()

    @patch.object(direct, "request")
    def test_reject_wrong_participants_or_time_window(self, api):
        now = datetime.now(timezone.utc)
        for changes in [{"from": {"id": "789"}}, {"id": "other"},
                        {"from": {"id": "123"}, "to": {"data": [{"id": "456"}]}},
                        {"to": {"data": [{"id": "123"}, {"id": "789"}]}},
                        {"to": {"data": [{"id": "789"}]}},
                        {"created_time": (now - timedelta(hours=24)).isoformat()},
                        {"created_time": (now + timedelta(minutes=5)).isoformat()},
                        {"created_time": now.replace(tzinfo=None).isoformat()},
                        {"created_time": None}]:
            api.reset_mock()
            api.side_effect = [self.thread, dict(self.incoming, **changes)]
            with self.assertRaises(ValueError):
                self.send()
            self.assertEqual(api.call_count, 2)

    @patch.dict(os.environ, {"REEL_META_VERSION": "v27.0", "REEL_IG_DIRECT_TOKEN": "fixture"})
    @patch.object(direct.http.client, "HTTPSConnection")
    def test_gets_then_one_post(self, client):
        conn = client.return_value
        replies = [self.thread, self.incoming, {"message_id": "m_2", "recipient_id": "456"}]
        conn.getresponse.side_effect = [
            Mock(status=200, read=Mock(return_value=json.dumps(row).encode())) for row in replies]
        out = self.send()
        self.assertTrue(out["accepted"])
        self.assertEqual(out["message_id"], "m_2")
        self.assertNotIn(self.draft, str(out))
        calls = conn.request.call_args_list
        self.assertEqual([call.args[0] for call in calls], ["GET", "GET", "POST"])
        self.assertTrue(calls[0].args[1].startswith("/v27.0/thread%2B1%3D?"))
        self.assertTrue(calls[1].args[1].startswith("/v27.0/m%2F1%3D%3D?"))
        self.assertEqual(calls[2].args[1], "/v27.0/123/messages")
        self.assertEqual(json.loads(calls[2].args[2]),
                         {"message": {"text": self.draft}, "recipient": {"id": "456"}})
        for call in calls:
            self.assertNotIn("fixture", call.args[1])
            self.assertEqual(call.args[3]["Authorization"], "Bearer fixture")
        client.assert_called_with("graph.instagram.com", timeout=30)

    @patch.object(direct, "request")
    def test_uncertain_reply_no_retry(self, api):
        for response in [{}, {"message_id": "m2", "recipient_id": "789"}]:
            api.reset_mock()
            api.side_effect = [self.thread, self.incoming, response]
            with self.assertRaisesRegex(ValueError, "Check Direct"):
                self.send()
            self.assertEqual(api.call_count, 3)

    @patch.dict(os.environ, {"REEL_META_VERSION": "v27.0", "REEL_IG_DIRECT_TOKEN": "fixture"})
    @patch.object(direct.http.client, "HTTPSConnection")
    def test_errors_do_not_echo_body_or_token(self, client):
        conn = client.return_value
        conn.getresponse.return_value = Mock(status=200, read=Mock(return_value=b'{"error":"secret text"}'))
        with self.assertRaises(ValueError) as err:
            direct.listing("123", fetch=True)
        self.assertNotIn("secret", str(err.exception))
        self.assertNotIn("fixture", str(err.exception))
