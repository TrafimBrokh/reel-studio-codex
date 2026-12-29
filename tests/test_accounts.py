"""Temporary profiles, synthetic IDs and offline provider doubles only."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
NODE = shutil.which("node")
sys.path.insert(0, str(S))
import accounts
import tool_accounts as tool


class AccountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fake profile ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for guard in (patch.object(accounts, "ROOT", self.root / "profiles"),
                      patch.dict(os.environ, {"HOME": temp.name, "PATH": os.defpath,
                                              "REEL_IG_USER_TOKEN_WORK": "fixtureA",
                                              "REEL_IG_USER_TOKEN": "fixtureB",
                                              "REEL_IG_PAGE_TOKEN_WORK": "fixtureC",
                                              "REEL_META_VERSION": "v1.0"}, clear=True),
                      patch("http.client.HTTPSConnection", side_effect=AssertionError("network"))):
            guard.start()
            self.addCleanup(guard.stop)
        self.session = SimpleNamespace()
        self.reg = tool.handle(self.session, {"action": "list"})
        self.actor = dict(name="WORK", service="instagram")

    def call(self, action, **data):
        request = dict(action=action, revision=self.reg["revision"], **self.actor)
        request.update(data)
        result = tool.handle(self.session, request)
        if "revision" in result:
            self.reg = result
        return result

    def save(self, *allow, **extra):
        data = dict(source="env", account="123", allow=list(allow))
        data.update(extra)
        return self.call("save", **data)

    def test_profile_switch_conflict_and_removal(self):
        self.assertIn("drive", self.reg["catalog"])
        first = self.save("comments")
        self.save("reply", account="456", name="SECOND")
        with self.assertRaises(ValueError):
            accounts.selected("instagram", "WORK")
        with self.assertRaises(ValueError):
            self.call("use", revision=first["revision"])
        self.call("use")
        p = accounts.selected("instagram", "WORK")
        self.assertEqual(p["allow"], ["comments"])
        with self.assertRaises(ValueError):
            accounts.child_env(p, "reply")
        self.assertEqual(accounts.child_env(p, "comments")[accounts.USER], "fixtureA")
        self.assertEqual(os.environ[accounts.USER], "fixtureB")
        path = accounts.ROOT / "profiles.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("fixture", path.read_text())
        self.call("remove")
        self.assertNotIn("instagram", self.reg["active"])
        self.assertEqual(len(self.reg["profiles"]), 1)

    def test_check_explicit_slots_only(self):
        self.save("reply", "comments", "inbox")
        self.assertEqual(self.call("check"), {"available": {"REEL_IG_USER_TOKEN_WORK": True,
                                                          "REEL_IG_DIRECT_TOKEN_WORK": False}})
        self.save("insights", service="tiktok", account="")
        with self.assertRaises(ValueError):
            self.save("comments", service="tiktok", account="")

    def test_only_generated_keychain_slot_and_no_fallback(self):
        p = accounts.profile("youtube", "SHOP", "keychain", ["insights"])
        with patch("subprocess.run", return_value=SimpleNamespace(stdout=b"synthetic\n")) as lookup:
            env = accounts.child_env(p, "insights")
        self.assertEqual(lookup.call_args.args[0], ["/usr/bin/security", "find-generic-password",
                                                  "-s", "reel-studio.accounts", "-a",
                                                  "YOUTUBE_ACCESS_TOKEN_SHOP", "-w"])
        self.assertEqual(env[accounts.YT], "synthetic")
        self.assertNotIn(accounts.USER, env)
        self.assertNotIn("REEL_IG_USER_TOKEN_WORK", env)
        with self.assertRaises(ValueError):
            accounts.child_env(accounts.profile("instagram", "OTHER", "env", ["reply"], "1"), "reply")

    def test_invalid_profiles_and_restricted_ui(self):
        for bad in [dict(service="../../script"), dict(name="../TOKEN"), dict(name="X\n"),
                    dict(source="PATH"), dict(allow=["exec"]), dict(account="--account")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.save("comments", **bad)
        self.save("publish", "comments", "reply")
        with patch("subprocess.run") as child:
            for op, fields in [("comments", {"media": "1", "path": "/tmp/x"}),
                               ("publish", {}), ("../../program", {})]:
                with self.assertRaises(ValueError):
                    self.call("read", op=op, fields=fields)
            with self.assertRaises(ValueError):
                accounts.run(accounts.selected("instagram", "WORK"), "publish", ["--account=2"])
            child.assert_not_called()

    def test_cli_executes_real_offline_adapters(self):
        def cli(*args):
            proc = subprocess.run([sys.executable, "-B", str(S/"accounts.py"), *args],
                                  check=True, capture_output=True, text=True)
            self.assertNotIn("fixture", proc.stdout + proc.stderr)
            return json.loads(proc.stdout)
        cli("save", "instagram", "WORK", "--account", "123", "--allow", "hide", "publish")
        result = cli("run", "instagram", "WORK", "hide", "333", "444")
        self.assertEqual(result["comment_id"], "444")
        self.assertIs(result["dry_run"], True)
        result = cli("run", "instagram", "WORK", "publish", "--video-url", "https://cdn.example.org/x.mp4")
        self.assertEqual(result["account"], "123")
        self.assertIs(result["dry_run"], True)

    def test_public_review_and_replay(self):
        self.save("reply")
        target = dict(op="reply", fields=dict(media="22", comment="33", text="Спасибо!\n"))
        with patch.object(tool, "online", return_value=dict(accepted="44")) as online:
            review = self.call("preview", **target)
            self.assertEqual(review["fields"], target["fields"])
            with self.assertRaises(ValueError):
                self.call("send", **target, review=review["review"], confirm="true")
            for change in (dict(text="Другой текст"), dict(comment="34")):
                review = self.call("preview", **target)
                with self.assertRaises(ValueError):
                    self.call("send", op="reply", fields=dict(target["fields"], **change),
                              review=review["review"], confirm=True)
            online.assert_not_called()
            args = dict(target, confirm=True, review=self.call("preview", **target)["review"])
            self.assertEqual(self.call("send", **args), {"accepted": "44"})
            with self.assertRaises(ValueError):
                self.call("send", **args)
            online.assert_called_once()

    def test_direct_expiry_stale_account_and_incoming_checks(self):
        self.save("direct_reply")
        fields = dict(conversation="thread1", recipient="321", inbound="m1", text="Private draft")
        with patch.object(tool, "online") as online:
            preview = self.call("preview", op="direct_reply", fields=fields)
            self.assertNotIn(fields["text"], str(vars(self.session)))
            with patch("time.monotonic", return_value=1e15), self.assertRaises(ValueError):
                self.call("send", op="direct_reply", fields=fields, confirm=True, review=preview["review"])
            preview = self.call("preview", op="direct_reply", fields=fields)
            self.save("direct_reply", account="456")
            with self.assertRaises(ValueError):
                self.call("send", op="direct_reply", fields=fields, confirm=True, review=preview["review"])
            online.assert_not_called()
        latest = dict(direction="incoming", contact_id="321", created_time=datetime.now(timezone.utc).isoformat())
        with patch("ig_direct.thread", return_value=([{"id":"m1"}], True)), \
                patch("ig_direct.detail", return_value=latest), \
                patch("ig_direct.request", return_value={"message_id":"m2", "recipient_id":"321"}) as api:
            self.assertEqual(tool.reply("instagram", "123", "direct_reply", fields, True), "m2")
            self.assertEqual(api.call_args.args[1]["message"]["text"], fields["text"])
            latest["contact_id"] = "999"
            with self.assertRaises(ValueError):
                tool.reply("instagram", "123", "direct_reply", fields, True)
            api.assert_called_once()

    def test_worker_read_mode_refuses_reply(self):
        payload = json.dumps(["youtube", "", "reply", {"comment":"thread", "text":"Never sent"}])
        result = subprocess.run([sys.executable, "-B", str(S/"tool_accounts.py"), "--read-only"],
                                input=payload, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid operation", result.stderr)

    def test_more_providers_and_no_secret_echo(self):
        with patch("youtube_comments.yt.api", return_value=dict(id="replyID")):
            fields = dict(comment="parent", text="ok")
            self.assertEqual(tool.reply("youtube", "", "reply", fields, True), "replyID")
        with patch("tiktok_comments.request", side_effect=[
                dict(comments=[dict(comment_id="1", video_id="2")]), dict(comment_id="3")]):
            fields = dict(comment="1", video="2", text="ok")
            self.assertEqual(tool.reply("tiktok", "business", "reply", fields, True), "3")
        with patch("gdrive.list_page", return_value=dict(files=[dict(name="clip", id="file")])):
            self.assertEqual(tool.read("drive", "", "list", {"folder":""}), [dict(label="clip", text="file")])
        self.save("comments")
        with patch("subprocess.run", return_value=SimpleNamespace(stdout=b'{"rows":["fixtureA"]}')) as child:
            with self.assertRaisesRegex(ValueError, "Сервис") as error:
                self.call("read", op="comments", fields=dict(media="123"))
            self.assertNotIn("fixtureA", str(error.exception))
            self.assertNotIn("fixtureA", str(child.call_args.args))
            self.assertNotIn("fixtureA", str(child.call_args.kwargs["input"]))

    @unittest.skipUnless(NODE, "node unavailable")
    def test_tool_registration(self):
        script = """
        global.registerTool = x => {
          if (x.id !== "accounts" || x.group !== "Проект" || typeof x.run !== "function") process.exit(1);
          global.registered = true;
        };
        require(process.argv[1]);
        if (!global.registered) process.exit(2);
        """
        subprocess.run([NODE, "-e", script, str(S.parent/"assets/editor/tools/accounts.js")],
                       check=True)


if __name__ == "__main__":
    unittest.main()
