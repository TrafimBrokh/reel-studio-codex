import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import tiktok_comments as tc


def run(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        tc.main(argv)
    return json.loads(out.getvalue())


def response(data, code=0):
    return Mock(status=200, read=Mock(return_value=json.dumps({"code": code, "data": data}).encode()))


@patch.dict(os.environ, {"REEL_TIKTOK_BUSINESS_TOKEN": "fixture"})
@patch("tiktok_comments.http.client.HTTPSConnection")
class TikTokComments(unittest.TestCase):
    listing = ["list", "authorized", "123"]
    reply = ["reply", "authorized", "123", "456", "--text", "Спасибо!"]
    page = {"comments": [{"video_id": "123", "comment_id": "456", "text": "Hi", "profile_image": "private"}],
            "has_more": True, "cursor": 11}

    def test_preview_and_changed_reply(self, https):
        self.assertTrue(run(self.listing)["dryRun"])
        preview = run(self.reply)
        self.assertTrue(preview["dryRun"])
        for argv in [self.reply[:-1]+["Other", "--confirm-reply", preview["confirmation"]],
                     self.reply[:-1]+[" "], self.listing+["--limit", "31", "--fetch"]]:
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run(argv)
        https.assert_not_called()

    def test_page(self, https):
        conn = https.return_value
        conn.getresponse.return_value = response(self.page)
        result = run(self.listing+["--fetch", "--cursor", "4"])
        self.assertEqual(result["nextCursor"], 11)
        self.assertEqual(result["comments"], [{"comment_id": "456", "text": "Hi"}])
        method, url = conn.request.call_args.args
        self.assertEqual(method, "GET")
        self.assertEqual(parse_qs(urlsplit(url).query)["cursor"], ["4"])
        self.assertNotIn("fixture", url)
        self.assertEqual(conn.request.call_args.kwargs["headers"]["Access-Token"], "fixture")

    def test_send(self, https):
        conn = https.return_value
        conn.getresponse.side_effect = [response(self.page), response({"comment_id": "789"})]
        preview = run(self.reply)
        result = run(self.reply + ["--confirm-reply", preview["confirmation"]])
        self.assertEqual(result["replyId"], "789")
        preflight, send = conn.request.call_args_list
        self.assertEqual(parse_qs(urlsplit(preflight.args[1]).query)["comment_ids"], ['["456"]'])
        self.assertEqual(send.args[:2], ("POST", "/open_api/v1.3/business/comment/reply/create/"))
        self.assertEqual(json.loads(send.args[2]), preview["reply"])

    def test_unverified_parent_and_error_redaction(self, https):
        conn = https.return_value
        confirm = run(self.reply)["confirmation"]
        conn.getresponse.side_effect = [response({"comments": []}), response({"text": "fixture"}, code=5)]
        for _ in range(2):
            with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                run(self.reply + ["--confirm-reply", confirm])
            self.assertNotIn("fixture", err.getvalue())
        self.assertEqual([call.args[0] for call in conn.request.call_args_list], ["GET", "GET"])
