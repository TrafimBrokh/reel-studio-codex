"""Automatic descriptions on editor import, without a model or network."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import studio


class AutoImport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root/"project.json"
        self.path.write_bytes(studio.encoded(dict(version=2, fps=30, width=128, height=128, clips=[])))
        self.video = self.root/"original.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=128x128:d=0.4",
                        "-c:v", "libx264", str(self.video)], check=True)
        self.video_data = self.video.read_bytes()

    def upload(self, project, name="new video.mp4"):
        return project.upload(name, io.BytesIO(self.video_data), len(self.video_data))

    def wait(self, project):
        deadline = time.monotonic()+5
        while project.scene_status()["indexing"] and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(project.scene_status()["indexing"], 0)

    @staticmethod
    def fixture(src, folder):
        folder.mkdir()
        row = dict(id="s00001", path=str(src), start=0, end=.4, thumbnail="missing.jpg",
                   labels=["typing"], ocr="", speech="", description="Someone typing.")
        (folder/"index.json").write_bytes(studio.encoded(dict(version=1, scenes=[row])))
        (folder/"clip.json").write_bytes(studio.encoded(dict(revision=studio.semantic.REVISION,
                                                            vectors={"s00001": {"image": src.name}})))

    def test_async_cache_reopen_and_merged_search(self):
        external = self.root/"library"
        self.fixture(self.video, external)
        (self.root/"text_model_quantized.onnx").touch()
        gate = threading.Event()

        def slow(src, folder):
            gate.wait(3)
            self.fixture(src, folder)

        with patch.object(studio.semantic, "MODEL", self.root), patch.object(
                studio.Project, "index_video", side_effect=slow) as index:
            session = studio.Project(self.path, self.root, index=external)
            one = self.upload(session)
            two = self.upload(session)
            self.assertEqual(session.scene_status()["indexing"], 2)
            gate.set()
            self.wait(session)
            self.assertEqual(len(session.scene_status(1)["scenes"]), 2)
            self.assertIn("печатает", session.scenes[-1]["searchTerms"])
            ids = [row["id"] for row in session.scenes]
            self.assertEqual(len(set(ids)), 3)
            self.assertEqual([s["path"] for s in session.scenes[1:]], [one["path"], two["path"]])
            self.assertFalse((session.storage/"scenes").stat().st_mode & 0o077)

            # A cache copied from elsewhere must never grant access to other files.
            saved = next((session.storage/"scenes").glob("*/index.json"))
            data = json.loads(saved.read_text())
            data["scenes"][0]["path"] = str(self.root/"unrelated.mp4")
            saved.write_bytes(studio.encoded(data))
            reopened = studio.Project(self.path, self.root, index=external)
            self.wait(reopened)
            self.assertEqual([s["id"] for s in reopened.scenes], ids)
            self.assertEqual(index.call_count, 2)
            self.assertEqual(reopened.scene_status()["indexErrors"], [])

            def search(command, **kwargs):
                folder = Path(command[-2])
                vectors = json.loads((folder/"clip.json").read_text())["vectors"]
                self.assertEqual(set(vectors), set(ids))
                self.assertEqual(vectors[ids[0]]["image"], self.video.name)
                self.assertEqual(vectors[ids[1]]["image"], one["name"])
                return subprocess.CompletedProcess(command, 0, stdout=json.dumps([dict(id=i) for i in ids[::-1]]))

            with patch.object(studio.subprocess, "run", side_effect=search) as worker:
                self.assertEqual(reopened.rank_scenes("typing"), ids[::-1])
                worker.assert_called_once()

    def test_failure_retains_source_and_processes_next_upload(self):
        def index(src, folder):
            if src.name == "broken.mp4":
                raise ValueError("invalid index")
            self.fixture(src, folder)

        session = studio.Project(self.path, self.root)
        with patch.object(session, "index_video", side_effect=index):
            asset = self.upload(session, "broken.mp4")
            self.upload(session)
            self.wait(session)
        self.assertIn(asset["path"], session.assets)
        self.assertEqual(session.scene_status()["indexErrors"], ["broken.mp4"])
        self.assertEqual(len(session.scenes), 1)


if __name__ == "__main__":
    unittest.main()
