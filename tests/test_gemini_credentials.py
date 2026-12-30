"""Use a fake Keychain and never contact Google or the local credential store."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import gemini_credentials as credentials
import gemini_review
import tool_film_review


class GeminiCredentials(unittest.TestCase):
    def setUp(self):
        for context in (patch.dict(os.environ, {"OTHER_SECRET": "ignored"}, clear=True),
                        patch.object(sys, "platform", "darwin")):
            context.start()
            self.addCleanup(context.stop)
        helper = patch.object(credentials.subprocess, "run")
        self.run = helper.start()
        self.addCleanup(helper.stop)
        self.run.return_value = subprocess.CompletedProcess([], 0, stdout=b"fixture-test_key.1\n")

    def test_metadata_only_in_editor(self):
        self.assertIs(tool_film_review._gemini_ready(), True)
        args, opts = self.run.call_args
        self.assertEqual(args[0], ["/usr/bin/security", "find-generic-password",
                                   "-s", "reel-studio.gemini", "-a", "GEMINI_API_KEY"])
        self.assertEqual(opts["stdout"], subprocess.DEVNULL)
        self.assertEqual(opts["stderr"], subprocess.DEVNULL)
        self.assertNotIn("OTHER_SECRET", opts["env"])

    def test_explicit_upload_required_before_password(self):
        for flag in (1, "true", False, None):
            with self.assertRaises(ValueError):
                credentials.for_review(allow_upload=flag)
            with self.assertRaises(ValueError):
                gemini_review.review("test.mp4", allow_upload=flag)
        self.run.assert_not_called()
        with patch.object(gemini_review, "_prepare", side_effect=ValueError("test stop")):
            with self.assertRaisesRegex(ValueError, "test stop"):
                gemini_review.review("test.mp4", allow_upload=True)
        self.run.assert_called_once()
        args, opts = self.run.call_args
        self.assertEqual(args[0][-1], "-w")
        self.assertEqual(opts["stdout"], subprocess.PIPE)
        self.assertEqual(opts["stderr"], subprocess.DEVNULL)
        self.assertNotIn("fixture-test_key", str(self.run.call_args))
        self.assertNotIn(credentials.ACCOUNT, os.environ)

    def test_explicit_environment_wins_even_when_disabled(self):
        os.environ[credentials.ACCOUNT] = "  fixture-key  "
        self.assertTrue(credentials.available())
        self.assertEqual(credentials.for_review(allow_upload=True), "fixture-key")
        for value in ("", "  ", "bad\nheader", "x"*257, "key?"):
            os.environ[credentials.ACCOUNT] = value
            self.assertFalse(credentials.available())
            with self.assertRaises(ValueError):
                credentials.for_review(allow_upload=True)
        self.run.assert_not_called()

    def test_keychain_denial_and_malformed_data_never_echo_output(self):
        for raw in (b"", b"bad\nheader", b"a"*257, b"private\xff", b"private!"):
            self.run.return_value = subprocess.CompletedProcess([], 0, stdout=raw)
            with self.assertRaisesRegex(ValueError, "Connect-Gemini.command") as err:
                credentials.for_review(allow_upload=True)
            self.assertNotIn("private", str(err.exception))
        self.run.return_value = subprocess.CompletedProcess([], 44, stdout=b"private")
        for err in (None, OSError("private"), subprocess.TimeoutExpired("private", 3)):
            self.run.side_effect = err
            self.assertFalse(credentials.available())
            with self.assertRaisesRegex(ValueError, "Connect-Gemini.command") as raised:
                credentials.for_review(allow_upload=True)
            self.assertNotIn("private", str(raised.exception))

    def test_other_platform_skips_keychain(self):
        with patch.object(sys, "platform", "linux"):
            self.assertFalse(credentials.available())
            with self.assertRaisesRegex(ValueError, "GEMINI_API_KEY"):
                credentials.for_review(allow_upload=True)
        self.run.assert_not_called()


@unittest.skipUnless(sys.platform == "darwin", "Requires macOS")
class NativeSetup(unittest.TestCase):
    def test_setup_request_and_response_offline(self):
        src = Path(credentials.__file__).with_name("connect-gemini.swift")
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp)/"check"
            subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-D", "SETUP_TEST",
                            str(src), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-typecheck",
                            "-target", os.uname().machine+"-apple-macosx14.0", str(src)], check=True)


if __name__ == "__main__":
    unittest.main()
