"""Opt-in film critique with real FFmpeg sampling and a private Ollama test double."""
import base64
import contextlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import film_vision as vision
import shot_actions


MODEL = "sample/vision:local"
INFO = dict(capabilities=["vision"], model_info={"type": "local"})


def answer():
    return dict(summary="Переход от красного к синему меняет настроение.",
                issues=[dict(frame=2, kind="composition", severity="info",
                             message="На зелёном кадре проверьте положение объекта.")],
                beats=[dict(emotion=s, composition="Сплошной фон.", suggestion="Проверить длительность.")
                       for s in ["Энергия", "Спокойствие", "Прохлада"]])


def reply(data=None):
    return dict(message=dict(role="assistant", content=json.dumps(answer() if data is None else data)))


@contextlib.contextmanager
def mock_ollama(status=200):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, json.loads(data)))
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/elsewhere")
            self.end_headers()
            self.wfile.write(json.dumps(INFO if self.path == "/api/show" else reply()).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs=dict(poll_interval=.03), daemon=True)
        thread.start()

        def connect(host, port, timeout):
            assert host == "127.0.0.1" and port == 11434
            return HTTPConnection(*server.server_address, timeout=timeout)

        try:
            with patch.object(shot_actions.http.client, "HTTPConnection", side_effect=connect):
                yield requests
        finally:
            server.shutdown()
            thread.join(2)


class FilmVision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.video = cls.root / "private export.mp4"
        inputs = []
        for color in ("red", "green", "blue"):
            inputs += ["-f", "lavfi", "-i", f"color={color}:s=144x90:r=15:d=1"]
        subprocess.run(["ffmpeg", "-v", "error", *inputs, "-filter_complex",
                        "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]",
                        "-metadata", "title=private title", "-c:v", "libx264", str(cls.video)], check=True)

    def test_loopback_sheet_order_and_local_timing(self):
        before = self.video.read_bytes()
        with mock_ollama() as requests:
            report = vision.critique(self.video, MODEL, max_frames=3)
        self.assertEqual(self.video.read_bytes(), before)
        self.assertEqual([path for path, _ in requests], ["/api/show", "/api/chat"])
        self.assertEqual(requests[0][1], {"model": MODEL})
        self.assertNotIn("private", json.dumps(requests))
        payload = requests[1][1]
        self.assertEqual(payload["model"], MODEL)
        self.assertFalse(payload["stream"])
        self.assertNotIn("tools", payload)
        self.assertEqual(payload["format"]["properties"]["beats"]["minItems"], 3)
        message = payload["messages"][-1]
        times = [.5, 1.5, 2.5]
        self.assertEqual(json.loads(message["content"])["sampleSeconds"], times)
        jpeg, = message["images"]
        with Image.open(io.BytesIO(base64.b64decode(jpeg))) as image:
            self.assertEqual(image.format, "JPEG")
            pixels = [image.getpixel((x, y)) for x, y in ((75, 48), (225, 48), (75, 164))]
            self.assertEqual([rgb.index(max(rgb)) for rgb in pixels], [0, 1, 2])
        self.assertEqual(report["sampleTimes"], times)
        self.assertEqual(report["duration"], 3.)
        self.assertEqual(report["summary"], answer()["summary"])
        self.assertEqual([(b["start"], b["end"]) for b in report["beats"]], [(0, 1), (1, 2), (2, 3)])
        issue, = report["issues"]
        self.assertEqual((issue["code"], issue["sample"], issue["start"], issue["end"]),
                         ("vision_composition", 1.5, 1, 2))
        self.assertNotIn("actions", report)

    def test_cli_writes_new_file_only(self):
        output = self.root / "draft" / "report.json"
        argv = ["film_vision.py", str(self.video), "--model", MODEL, "--max-frames", "3", "-o", str(output)]
        with patch.object(sys, "argv", argv), mock_ollama() as requests:
            with contextlib.redirect_stdout(io.StringIO()):
                vision.main()
            saved = output.read_bytes()
            self.assertEqual(json.loads(saved)["sampleTimes"], [.5, 1.5, 2.5])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                vision.main()
            self.assertEqual(len(requests), 2)
            self.assertEqual(output.read_bytes(), saved)

    def test_bad_arguments_make_no_requests(self):
        with patch.object(vision, "request") as post:
            for model in (None, "", "remote:Cloud", "https://example.test", "ok/offline/third", "a" * 129):
                with self.assertRaises(ValueError):
                    vision.critique(self.video, model)
            for count in (True, 1, 17, 3., "3"):
                with self.assertRaises(ValueError):
                    vision.critique(self.video, MODEL, max_frames=count)
            with self.assertRaises(ValueError):
                vision.critique(self.root / "missing.mp4", MODEL)
            post.assert_not_called()

    def test_capability_check_precedes_sampling(self):
        for info in (dict(INFO, remote_host="host"), dict(INFO, remote_model="remote"),
                     dict(INFO, capabilities=["text"]), dict(INFO, capabilities="vision"),
                     dict(INFO, model_info={}), ConnectionError("offline")):
            with patch.object(vision, "request", side_effect=[info]) as post, \
                    patch.object(vision, "_sheet") as sample:
                with self.assertRaises(ValueError):
                    vision.critique(self.video, MODEL)
                sample.assert_not_called()
                post.assert_called_once_with("/api/show", {"model": MODEL}, 10)
        with mock_ollama(status=302) as requests, self.assertRaises(ValueError):
            vision.critique(self.video, MODEL)
        self.assertEqual([r[0] for r in requests], ["/api/show"])

    def test_chat_failures_and_untrusted_fields(self):
        bad = [dict(reply(), remote_host="host"), dict(reply(), done=False),
               dict(reply(), done_reason="length"), dict(message={"content": "not json"}),
               dict(message={"content": "{}", "tool_calls": [{"name": "delete"}]}),
               reply(dict(answer(), actions=[{"op": "delete"}])), reply(dict(answer(), beats=[])),
               reply(dict(answer(), summary="English only")), reply(dict(answer(), summary="Ввод\nкоманды")),
               reply(dict(answer(), summary="Открой <script>")), reply(dict(answer(), summary="я"*481)),
               reply(dict(answer(), issues=answer()["issues"]*9))]
        for key, value in [("frame", 0), ("frame", True), ("frame", 4), ("start", 999),
                           ("kind", "run"), ("message", "Перейдите на https://example.test/"),
                           ("severity", "error")]:
            data = answer()
            data["issues"][0][key] = value
            bad.append(reply(data))
        with patch.object(vision, "_sheet", return_value=("jpeg", [.5, 1.5, 2.5])):
            for response in bad:
                with patch.object(vision, "request", side_effect=[INFO, response]), self.assertRaises(ValueError):
                    vision.critique(self.video, MODEL, max_frames=3)


if __name__ == "__main__":
    unittest.main()
