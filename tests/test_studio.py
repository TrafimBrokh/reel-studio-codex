"""Exercise the loopback editor without exposing a project directory or requiring a browser."""
import http.client
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import studio


class Editor(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.media = self.root / "example.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=128x128:r=30:d=1",
                        "-c:v", "libx264", str(self.media)], check=True)
        self.project = {"name": "Проверка", "version": 2, "fps": 30, "width": 128, "height": 128,
                        "background": "#111111", "clips": [{"id": "test", "path": self.media.name,
                        "kind": "video", "at": 0, "duration": 1, "track": 0}]}
        self.file = self.root/"project.json"
        self.file.write_text(json.dumps(self.project))
        self.index = self.root/"index.json"
        self.index.write_text(json.dumps({"scenes": [{"path": str(self.media), "thumbnail": "missing.jpg",
                                                     "start": 0, "end": 1, "labels": ["mountain"]}]}))
        self.server = studio.Server(studio.Project(self.file, self.root, index=self.index))
        thread = threading.Thread(target=self.server.serve_forever, args=(.03,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, endpoint, data=None, expected=200, headers=None, raw=False, prefix=True):
        conn = http.client.HTTPConnection(self.server.host, timeout=10)
        try:
            url = self.server.prefix + endpoint if prefix else endpoint
            headers = dict({"Origin": self.server.origin}, **(headers or {}))
            if isinstance(data, dict):
                data = json.dumps(data).encode()
            conn.request("GET" if data is None else "POST", url, body=data, headers=headers)
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, expected, body[:300])
            return (body, response.headers) if raw else json.loads(body)
        finally:
            conn.close()

    def test_readonly_chat_does_not_block_project_access(self):
        def read_only(session, data):
            finished = threading.Event()

            def inspect():
                with session.lock:
                    finished.set()

            reader = threading.Thread(target=inspect, daemon=True)
            reader.start()
            return {"unlocked": finished.wait(timeout=2)}

        with patch.dict(studio.TOOLS, {"chat": "tool_chat", "voice_chat": "tool_voice_chat"}), \
                patch.object(studio.importlib, "import_module") as loader:
            loader.return_value.handle.side_effect = read_only
            for tool in ("chat", "voice_chat"):
                result = self.call("api/tool/" + tool, {"project": self.project})
                self.assertTrue(result["unlocked"])

    def test_workbench(self):
        for file in ["workbench.js"] + self.call("api/tools")["scripts"]:
            self.assertIn("javascript", self.call(file, raw=True)[1]["Content-Type"])
        self.call("api/tool/../../example", {"project": self.project}, expected=404)
        self.call("api/tool/unknown", {"project": self.project}, expected=404)
        with patch.dict(studio.TOOLS, {"demo": "test_only"}), patch.object(studio.importlib, "import_module") as loader:
            loader.return_value.handle.return_value = {"ok": True}
            self.assertTrue(self.call("api/tool/demo", {"project": self.project})["ok"])
            self.project["clips"][0]["path"] = "not-registered.mp4"
            self.call("api/tool/demo", {"project": self.project}, expected=400)
            loader.return_value.handle.assert_called_once()

    def test_phrase_returns_source_range(self):
        item = self.server.session.scenes[0]
        item["words"] = [dict(start=.15, end=.3, text="Here"), dict(start=.42, end=.87, text="we go!")]
        hits = self.call("api/quotes", {"phrase": "Here we go"})
        self.assertEqual([(h["path"], h["start"], h["end"]) for h in hits], [(item["path"], .15, .87)])
        self.assertFalse(self.call("api/quotes", {"phrase": "Not here"}))
        self.call("api/quotes", {"phrase": []}, expected=400)

    def test_hd_proxy_keeps_export_original(self):
        for size in ("1920x1080", "1080x1920"):
            name = size + ".mp4"
            original = self.root/name
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s="+size+":d=0.16",
                            "-c:v", "libx264", "-threads", "2", str(original)], check=True)
            data = self.server.session.add(name)
            proxy = self.server.session.files[data["src"]].get()
            info = studio.media_info(proxy)
            self.assertEqual(sorted([info["width"], info["height"]]), [720, 1280])
            self.assertEqual(self.call(data["original"], raw=True)[0], original.read_bytes())
            self.assertEqual(self.call(data["src"], raw=True)[0], proxy.read_bytes())
            self.assertEqual(data["path"], name)
            self.assertEqual([data["width"], data["height"]], list(map(int, size.split("x"))))

    def test_queue_lifetime_and_poll(self):
        session = self.server.session
        with studio.tool_tasks.scheduler(session):
            self.assertIsNotNone(session.task_queue)
            self.assertEqual(self.call("api/tasks"), studio.tool_tasks.status(session))
        self.assertIsNone(session.task_queue)

    def test_isolation(self):
        self.call("/api/project", expected=403, prefix=False)
        self.call("api/project", headers={"Host": "invalid.local"}, expected=403)
        self.call("api/save", self.project, headers={"Origin": "https://example.com"}, expected=403)
        self.call("../studio.py", expected=404)
        self.call("project.json", expected=404)
        self.call("api/import?name=..%2Ffile.mp4", b"x", expected=400)
        self.call("api/import?name=file.html", b"x", expected=400)
        self.project["clips"][0]["path"] = str(self.root/"another.mp4")
        self.call("api/render", self.project, expected=400)
        self.call("api/save", self.project, expected=400)
        self.assertNotEqual(json.loads(self.file.read_text()), self.project)

    def test_read_and_save(self):
        page, headers = self.call("", raw=True)
        self.assertIn(b"Reel Studio", page)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        view = self.call("api/project")
        self.assertEqual(view["scenes"][0]["path"], self.media.name)
        self.assertIn("горы", view["scenes"][0]["searchTerms"])
        asset, = view["assets"]
        data, headers = self.call(asset["src"], headers={"Range": "bytes=10-17"}, expected=206, raw=True)
        self.assertEqual(data, self.media.read_bytes()[10:18])
        self.assertEqual(headers["Content-Range"], f"bytes 10-17/{self.media.stat().st_size}")
        self.call(asset["src"], headers={"Range": "bytes=9999999-"}, expected=416, raw=True)
        self.assertTrue(self.call(asset["thumb"], raw=True)[0].startswith(b"\xff\xd8"))
        self.assertEqual(self.call(asset["src"], headers={"Range": "bytes=-7"}, expected=206, raw=True)[0],
                         self.media.read_bytes()[-7:])
        original = self.file.read_bytes()
        self.project["name"] = "Second edit"
        self.assertTrue(self.call("api/save", self.project)["ok"])
        self.assertEqual((self.server.session.storage/"previous.json").read_bytes(), original)
        self.assertEqual(json.loads(self.file.read_text()), self.project)
        self.file.write_bytes(original)
        self.call("api/save", self.project, expected=400)
        self.assertEqual(self.file.read_bytes(), original)

    def test_semantic(self):
        session = self.server.session
        session.semantic_index = None
        self.call("api/rank", {"query":"mountain"}, expected=400)
        session.semantic_index = self.root
        self.call("api/rank", {"query":" "}, expected=400)
        (self.root/"clip.json").write_text("{}")
        result = subprocess.CompletedProcess([], 0, stdout=b'[{"id":"s1"}]')
        with patch.object(studio.subprocess, "run", return_value=result) as invoke:
            self.assertEqual(self.call("api/rank", {"query":"lake"}), ["s1"])
            self.assertEqual(invoke.call_args.args[0][-2:], [str(self.root),"lake"])

    def test_add_sound(self):
        sounds = self.call("api/sfx")
        item = self.call("api/sfx", {"id":sounds[0]["id"]})["asset"]
        self.assertEqual(item["kind"], "audio")
        self.assertEqual(len(studio.Project(self.file, self.root).assets), 2)
        self.call("api/sfx", {"id": "../unknown"}, expected=400)

    def test_history(self):
        item = self.call("api/snapshot", {"name": "First"})
        self.assertEqual(self.call("api/versions")[0]["id"], item["id"])
        self.call("api/save", dict(self.project, name="Second"))
        self.assertEqual(len(self.call("api/versions")), 2)
        self.assertEqual(self.call("api/restore", {"id": item["id"]}), self.project)
        self.assertEqual(json.loads(self.file.read_bytes())["name"], "Second")
        self.call("api/restore", {"id": "../"}, expected=400)

    def test_restore_reopens_removed_media_after_restart(self):
        empty = dict(self.project, clips=[])
        self.call("api/save", empty)
        version = self.call("api/versions")[0]["id"]
        self.server.session = studio.Project(self.file, self.root)
        self.assertEqual(self.call("api/project")["assets"], [])
        self.call("api/save", self.project, expected=400)
        self.call("api/restore", {"id": version, "clips": self.project["clips"]}, expected=400)
        self.assertEqual(self.call("api/project")["assets"], [])

        restored = self.call("api/restore", {"id": version})
        self.assertEqual(restored, self.project)
        view = self.call("api/project")
        self.assertEqual(view["project"], empty)
        self.assertEqual(json.loads(self.file.read_bytes()), empty)
        asset, = view["assets"]
        self.assertEqual(asset["path"], self.media.name)
        self.assertEqual(self.call(asset["src"], raw=True)[0], self.media.read_bytes())
        self.call("api/restore", {"id": version})
        self.assertEqual(self.call("api/project")["assets"], [asset])
        self.assertTrue(self.call("api/save", restored)["ok"])
        self.assertEqual(json.loads(self.file.read_bytes()), self.project)

    def test_failed_restore_does_not_register_any_media(self):
        original = self.project["clips"][0]
        offline = dict(original, id="offline", path="absent.mp4")
        previous = dict(self.project, clips=[original, offline])
        item = studio.versions.snapshot(self.file, "Old edit", raw=studio.encoded(previous))
        self.call("api/save", dict(self.project, clips=[]))
        self.server.session = studio.Project(self.file, self.root)
        self.call("api/restore", {"id": item["id"]}, expected=400)
        self.assertEqual(self.call("api/project")["assets"], [])
        self.assertEqual(self.server.session.files, {})
        self.call("api/save", self.project, expected=400)

    def test_import_and_render(self):
        clip = self.call("api/import?name=new.mp4", self.media.read_bytes())["asset"]
        self.assertEqual(clip["kind"], "video")
        self.assertEqual(len(studio.Project(self.file, self.root).assets), 2)
        self.project["clips"][0]["path"] = clip["path"]

        def render(project, root, folder, progress):
            folder.mkdir()
            progress(.5)
            (folder/"export.mp4").write_bytes(self.media.read_bytes())
            return folder/"export.mp4"

        with patch.object(studio.timeline, "render", render):
            self.assertTrue(self.call("api/render", self.project)["ok"])
            for _ in range(100):
                status = self.call("api/status")
                if status["state"] != "running":
                    break
                time.sleep(.01)
            self.assertEqual(status["state"], "done")
            self.assertEqual(self.call(status["url"], raw=True)[0], self.media.read_bytes())
