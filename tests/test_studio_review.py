"""Verify the editor review path with a disposable project and the real renderer."""
from pathlib import Path
import copy
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import studio
import tool_film_review as review


class EditorReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        src = self.root/"example.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x240:d=1:r=30",
                        "-c:v", "libx264", "-threads", "1", str(src)], check=True)
        project = dict(version=2, name="Test", fps=30, width=160, height=240, clips=[
            dict(id="v", track=0, kind="video", path=src.name, at=0, duration=1),
            dict(id="t", track=1, kind="text", text="Hello", x=.98, y=.96, fontSize=22, at=0, duration=1)])
        self.file = self.root/"edit.json"
        self.file.write_text(json.dumps(project))
        self.session = studio.Project(self.file, self.root)
        self.project = copy.deepcopy(self.session.project)

    def call(self, action, **opts):
        with self.session.lock:
            return review.handle(self.session, dict(action=action, project=self.project, **opts))

    def result(self):
        until = time.monotonic()+80
        while time.monotonic() < until:
            state = self.call("status")
            if state["state"] != "running":
                self.assertEqual(state["state"], "done", state.get("error"))
                return state
            time.sleep(.12)
        self.fail("Review worker stalled")

    @unittest.skipUnless(sys.platform == "darwin", "Native video renderer")
    def test_verify_and_apply_without_mutating_sources(self):
        before = self.file.read_bytes()
        self.assertEqual(self.call("status")["state"], "idle")
        response = self.call("start", fix=True, csv="seconds,retention_percent\n0,100\n1,67")
        state = self.result()
        self.assertEqual(state["id"], response["id"])
        self.assertTrue(state["reuse"])
        self.assertTrue(state["report"]["repair"]["changes"])
        self.assertEqual(state["report"]["retention"]["points"][-1]["percent"], 67)
        for key in ("original", "fixed", "html", "json"):
            path = self.session.files[state["links"][key]]
            self.assertTrue(path.is_file() and path.stat().st_size)
        with self.assertRaises(ValueError):
            self.call("apply", id=state["id"], locked=[1])
        new = self.call("apply", id=state["id"])["project"]
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(self.session.project, self.project)
        self.assertLess(new["clips"][1]["y"], .82)
        self.assertEqual(new["clips"][0], self.project["clips"][0])
        self.project["name"] = "Changed"
        self.assertFalse(self.call("status")["current"])
        with self.assertRaises(ValueError):
            self.call("apply", id=state["id"])

    def test_options_and_unsupported_actions(self):
        with patch.dict(os.environ, REEL_CHAT_MODEL="", REEL_REVIEW_MODEL=""):
            for options in (dict(vision=True), dict(vision="true"), dict(locked=[-1]),
                            dict(locked=[False]), dict(csv="a"*(2*1024**2+1))):
                with self.assertRaises(ValueError):
                    self.call("start", **options)
        with self.assertRaises(ValueError):
            self.call("apply", id="unknown")
        with self.assertRaises(ValueError):
            self.call("open")

    def test_background_review_reuses_matching_export_and_blocks_duplicates(self):
        self.session.last_full_export = (self.project, self.root/"example.mp4")
        event = threading.Event()
        seen = []

        def fake(video, folder, **kwargs):
            seen.append(video)
            event.wait(5)
            folder.mkdir()
            for file in ("review.html", "review.json"):
                (folder/file).write_text("ok")
            return {"repair": None}

        with patch.object(review.film_review, "review", fake), patch.object(review.timeline, "render") as renderer:
            self.assertEqual(self.call("start")["state"], "running")
            try:
                with self.assertRaises(ValueError):
                    self.call("start")
            finally:
                event.set()
            result = self.result()
            self.assertEqual(seen, [self.root/"example.mp4"])
            self.assertEqual(renderer.call_count, 0)
            self.assertEqual(result["state"], "done")
            self.assertNotIn("fixed", result["links"])
