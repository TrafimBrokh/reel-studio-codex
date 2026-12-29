"""Offline batch and transport tests. The ssh executable here is a local stub."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/"plugins/reel-studio/skills/edit/scripts"


class Queue(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = root = Path(folder.name)
        self.tool = root/"jobs.py"
        for name in ("jobs.py", "project.py", "reel.py", "captions.py", "tracks.py"):
            shutil.copy(SCRIPTS/name, root/name)
        self.engine = root/"timeline.py"
        self.engine.write_text('''import json,sys,time
from pathlib import Path
src = Path(sys.argv[2])
data = json.loads(src.read_text())
if data.get("name") == "Fail":
    sys.exit(1)
video = src.parent/data["clips"][0]["path"]
assert video.read_bytes()[4:8] == b"ftyp"
target = Path(sys.argv[sys.argv.index("--out")+1])
time.sleep(.12)
target.mkdir()
(target/("export."+sys.argv[sys.argv.index("--format")+1])).write_bytes(b"finished")
(target/"build.md").write_text(json.dumps(data))
(target/"project.json").write_text(json.dumps(data))
''')
        # A fake SSH client runs the receiver as a local child with no network.
        ssh = root/"ssh"
        ssh.write_text('''#!/usr/bin/env python3
import os,shlex,sys
from pathlib import Path
assert sys.argv[-2] == "studio"
Path(os.environ["HOME"], "invoked").touch()
args=shlex.split(sys.argv[-1])
os.execvp(args[0],args)
''')
        ssh.chmod(0o700)
        (root/".ssh").mkdir()
        (root/".ssh"/"config").write_text("Host studio\n  Hostname localhost\n")
        # No system PATH fallback for SSH in these tests.
        for executable in ("python3", "ffprobe"):
            (root/executable).symlink_to(shutil.which(executable))
        self.env = dict(os.environ, HOME=str(root), PATH=str(root))
        self.media = root/"Вход 1.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=128x128:d=0.1",
                        "-c:v", "libx264", str(self.media)], check=True)
        self.project = root/"input.json"
        self.data = {"version": 2, "width": 1080, "height": 1920, "fps": 30, "private": "omit",
                     "clips": [{"kind": "video", "path": self.media.name, "extra": "omit"},
                               {"kind": "video", "path": self.media.name},
                               {"kind": "text", "text": "Hi", "caption": True, "path": "omit"}]}
        for i, clip in enumerate(self.data["clips"]):
            clip.update(id=f"c{i}", track=i, at=0, duration=.1)
        self.project.write_text(json.dumps(self.data))
        self.ssh = ["--ssh", "studio", "--remote-script", str(self.engine)]

    def cli(self, *args, error=False):
        result = subprocess.run([sys.executable, "-B", self.tool, *args], env=self.env,
                                cwd=self.root, timeout=15, capture_output=True, text=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def await_batch(self):
        out = self.root/"out"
        for _ in range(150):
            state = json.loads((out/"status.json").read_text())
            if state["state"] in ("done", "error"):
                return self.cli("status", "out")
            time.sleep(.05)
        self.fail((out/"worker.log").read_text())

    def test_batch_continues_after_failure(self):
        (self.root/"fail.json").write_text(json.dumps(dict(self.data, name="Fail")))
        self.cli("submit", "fail.json", self.project, "--out", "out")
        self.project.write_text("{}")
        state = self.await_batch()
        self.assertEqual(state["state"], "error")
        self.assertEqual([j["state"] for j in state["jobs"]], ["error", "done"])
        self.assertEqual(Path(state["jobs"][1]["result"]).read_bytes(), b"finished")
        self.cli("submit", "fail.json", "--out", "out", error=True)

    def test_no_upload_without_explicit_consent(self):
        base = ["submit", self.project, "--out", "out"]
        self.cli(*base, *self.ssh, error=True)
        self.cli(*base, "--ssh", "unknown", "--remote-script", str(self.engine),
                 "--allow-upload", error=True)
        preview = self.cli(*base, *self.ssh, "--dry-run")
        self.assertEqual(len(preview["jobs"][0]["uploads"]), 1)
        self.assertNotIn("omit", str(preview["jobs"][0]["remote_project"]))
        self.assertFalse((self.root/"out").exists())
        self.assertFalse((self.root/"invoked").exists())

    def test_remote_roundtrip_without_network(self):
        self.cli("submit", self.project, "--out", "out", *self.ssh, "--allow-upload",
                 "--format", "webm", "--size", "720x1280")
        state = self.await_batch()
        self.assertEqual(state["state"], "done", (self.root/"out/worker.log").read_text())
        self.assertTrue((self.root/"invoked").is_file())
        dest = self.root/"out/001"
        self.assertEqual((dest/"export.webm").read_bytes(), b"finished")
        received = (dest/"build.md").read_text()
        self.assertNotIn("omit", received)
        self.assertTrue(json.loads(received)["clips"][2]["caption"])
        self.assertNotIn(self.media.name, received)
        local = json.loads((dest/"project.json").read_text())
        self.assertEqual(local["width"], 720)
        self.assertEqual((dest/local["clips"][0]["path"]).resolve(), self.media.resolve())
        self.assertEqual(local["clips"][2]["fontSize"], 43)

    def test_reject_nonmedia_before_transfer(self):
        self.media.write_bytes(b"not media")
        self.cli("submit", self.project, "--out", "out", *self.ssh, "--allow-upload", error=True)
        self.assertFalse((self.root/"invoked").exists())
