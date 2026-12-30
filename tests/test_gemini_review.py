"""Real local MP4 preparation, with every Gemini request intercepted before TLS."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import gemini_review as review


KEY = "test-key-not-a-credential"
FILE = "files/clip-1"
ORIGIN = "https://" + review.HOST
ROUTE = "/v1beta/" + FILE
SESSION = review.UPLOAD + "?upload_id=opaque-session"
NOTE = dict(start=0, end=0.5, category="opening", priority="medium",
            issue="Не сразу виден заголовок.", suggestion="Показать заголовок раньше.")
VERDICT = dict(summary="Смысл понятен с первых секунд.", notes=[NOTE])


def response(data=VERDICT):
    return {"candidates": [dict(finishReason="STOP", content=dict(parts=[
        dict(thought=True, text="ignore this"), dict(text=json.dumps(data, ensure_ascii=False))]))]}


class GeminiReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.mp4 = cls.root / "private-name.mp4"
        cls.silent = cls.root / "silent.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=128x72:r=10:d=1",
                        "-f", "lavfi", "-i", "anullsrc=d=1", "-metadata", "title=private-title",
                        "-c:a", "aac", "-c:v", "libx264", str(cls.mp4)], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(cls.mp4), "-an", "-c", "copy", str(cls.silent)],
                       check=True)

    def setUp(self):
        for p in (patch.dict(os.environ, GEMINI_API_KEY=KEY), patch.object(review.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        self.calls = []
        self.urls = ORIGIN + SESSION
        self.reply = response()
        self.status = "ACTIVE"
        self.fail = {}
        self.uri = ORIGIN + ROUTE
        self.polls = 0

        test = self

        class Connection:
            def __init__(self, host, timeout):
                test.assertEqual(host, review.HOST)
                test.assertTrue(0 < timeout <= 180)

            def request(self, method, target, body, headers):
                self.method, self.target = method, target
                test.assertNotIn(KEY, target)
                if target == SESSION:
                    test.assertNotIn("x-goog-api-key", headers)
                    body = body.read()
                else:
                    test.assertEqual(headers["x-goog-api-key"], KEY)
                test.calls.append((method, target, body, headers))

            def getresponse(self):
                status = test.fail.get((self.method, self.target), 200)
                if isinstance(status, Exception):
                    raise status
                self.status = status
                return self

            def getheader(self, name):
                test.assertEqual(name, "X-Goog-Upload-URL")
                return test.urls

            def read(self, size):
                if self.target == SESSION:
                    obj = {"file": {"name": FILE}}
                elif self.method == "GET":
                    test.polls += 1
                    state = "PROCESSING" if test.polls == 1 else test.status
                    obj = dict(name=FILE, state=state, uri=test.uri)
                else:
                    obj = test.reply
                return json.dumps(obj).encode()[:size]

            def close(self):
                pass

        p = patch.object(review.http.client, "HTTPSConnection", Connection)
        p.start()
        self.addCleanup(p.stop)

    def run_review(self, path=None, **options):
        return review.review(path or self.mp4, allow_upload=True, **options)

    def test_complete_mp4_with_audio_and_no_metadata(self):
        before = self.mp4.read_bytes()
        result = self.run_review(model="gemini-test")
        self.assertEqual(self.mp4.read_bytes(), before)
        self.assertEqual([(m, p) for m, p, _, _ in self.calls], [
            ("POST", review.UPLOAD), ("POST", SESSION), ("GET", ROUTE), ("GET", ROUTE),
            ("POST", "/v1beta/models/gemini-test:generateContent"), ("DELETE", ROUTE)])
        data = self.calls[1][2]
        self.assertEqual(len(data), int(self.calls[0][3]["X-Goog-Upload-Header-Content-Length"]))
        self.assertEqual(len(data), int(self.calls[1][3]["Content-Length"]))
        self.assertIn(b"private-title", before)
        self.assertNotIn(b"private-title", data)
        self.assertNotIn(b"private-name", self.calls[0][2] + self.calls[-2][2])
        self.assertNotIn(KEY.encode(), self.calls[-2][2])
        info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                          "stream=codec_type:format=duration", "-of", "json", "pipe:0"],
                                         input=data, capture_output=True, check=True).stdout)
        self.assertEqual([s["codec_type"] for s in info["streams"]], ["video", "audio"])
        self.assertAlmostEqual(float(info["format"]["duration"]), 1., delta=0.04)
        request = json.loads(self.calls[-2][2])
        self.assertNotIn("tools", request)
        self.assertEqual(request["contents"][0]["parts"][0]["fileData"],
                         {"mimeType": "video/mp4", "fileUri": self.uri})
        self.assertEqual(request["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(result, dict(VERDICT, model="gemini-test", duration=1., hasAudio=True,
                                      deleted=True, warnings=[]))

    def test_permission_and_local_checks_before_upload(self):
        for flag in [False, 1, "true", None]:
            with self.assertRaises(ValueError):
                review.review(self.mp4, allow_upload=flag)
        for key in ["", "broken\nheader"]:
            with patch.dict(os.environ, GEMINI_API_KEY=key), self.assertRaises(ValueError):
                self.run_review()
        for model in ["gemini-example?link=x", "gemini-sm/other", "", None]:
            with self.assertRaises(ValueError):
                self.run_review(model=model)
        invalid = self.root / "invalid.mp4"
        invalid.write_text("invalid")
        for path in [invalid, self.root / "not-found.mp4", self.root]:
            with self.assertRaises(ValueError):
                self.run_review(path)
        with patch.object(review, "MAX_BYTES", 5), self.assertRaises(ValueError):
            self.run_review()
        with patch.object(review, "MAX_SECONDS", .4), self.assertRaises(ValueError):
            self.run_review()
        self.assertEqual(self.calls, [])

    def test_untrusted_or_redirected_upload(self):
        for url in [None, "http://" + review.HOST + SESSION, ORIGIN + ".invalid" + SESSION,
                    ORIGIN + "@elsewhere" + SESSION, ORIGIN + "/different" + SESSION,
                    ORIGIN + SESSION + "\r\nheader", ORIGIN + SESSION + "&key=" + KEY]:
            self.urls = url
            with self.assertRaises(ValueError):
                self.run_review()
        self.fail[("POST", review.UPLOAD)] = 307
        with self.assertRaisesRegex(ValueError, "307"):
            self.run_review()
        self.assertTrue(all(call[1] == review.UPLOAD for call in self.calls))

    def test_no_retry_after_lost_upload_acknowledgement(self):
        self.fail[("POST", SESSION)] = TimeoutError(KEY + SESSION)
        with self.assertRaisesRegex(ValueError, "Удаление") as exc:
            self.run_review()
        self.assertNotIn(KEY, str(exc.exception))
        self.assertNotIn(SESSION, str(exc.exception))
        self.assertEqual(len(self.calls), 2)

    def test_processing_timeout_failure_and_wrong_file(self):
        for self.status in ["PROCESSING", "FAILED", "ACTIVE"]:
            self.uri = "https://example.invalid/" + FILE
            self.polls = 0
            with self.assertRaises(ValueError):
                self.run_review()
            self.assertLessEqual(self.polls, 60)
            self.assertEqual(self.calls[-1][:2], ("DELETE", ROUTE))
        self.assertFalse(any("generateContent" in call[1] for call in self.calls))

    def test_response_validation_and_cleanup(self):
        for bad in [dict(NOTE, start=False), dict(NOTE, start=float("nan")), dict(NOTE, end=2),
                    dict(NOTE, start=.6), dict(NOTE, category="script"), dict(NOTE, priority="other"),
                    dict(NOTE, category="audio"), dict(NOTE, issue="Подмена <img>"),
                    dict(NOTE, suggestion="Проверьте " + KEY), dict(NOTE, action="cut")]:
            with self.assertRaises(ValueError):
                review._verdict(response(dict(VERDICT, notes=[bad])), 1., False, KEY)
        for self.reply in [response(dict(VERDICT, actions=["cut"])), response(dict(VERDICT, notes=[NOTE]*11)),
                           {"candidates": [{"finishReason": "MAX_TOKENS"}]}, response("unstructured"),
                           {"oversize": "x"*review.MAX_REPLY}]:
            with self.assertRaises(ValueError):
                self.run_review()
            self.assertEqual(self.calls[-1][:2], ("DELETE", ROUTE))

    def test_no_retry_or_secret_leak(self):
        target = f"/v1beta/models/{review.DEFAULT_MODEL}:generateContent"
        self.fail[("POST", target)] = TimeoutError(KEY + SESSION)
        self.fail[("DELETE", ROUTE)] = 429
        with self.assertRaisesRegex(ValueError, "Удаление") as exc:
            self.run_review()
        self.assertNotIn(KEY, str(exc.exception))
        self.assertNotIn(SESSION, str(exc.exception))
        self.assertEqual(sum(call[1] == target for call in self.calls), 1)
        self.assertEqual(self.calls[-1][:2], ("DELETE", ROUTE))

    def test_preserve_result_when_cleanup_not_confirmed(self):
        self.fail[("DELETE", ROUTE)] = 503
        data = self.run_review(self.silent)
        self.assertFalse(data["hasAudio"])
        self.assertFalse(data["deleted"])
        self.assertTrue(data["warnings"])
        self.assertEqual(data["notes"], [NOTE])

    def test_cli_rejects_missing_or_abbreviated_consent(self):
        for opt in ([], ["--allow"], ["--allow-u"]):
            with patch.object(sys, "argv", ["gemini_review.py", str(self.mp4)] + opt), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    review.main()
                self.assertEqual(exc.exception.code, 2)
        self.assertEqual(self.calls, [])

    def test_cli_writes_new_file_only(self):
        out = self.root / "gemini.json"
        argv = ["gemini_review.py", str(self.mp4), "--allow-upload", "--out", str(out)]
        with patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
            review.main()
            calls = len(self.calls)
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                review.main()
            self.assertEqual(len(self.calls), calls)
            self.assertTrue(json.loads(out.read_text())["deleted"])
            self.assertNotIn(KEY, out.read_text())
