"""SSH is a local stub, with no network or access to a real SSH config."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import PIL


S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"


class Detached(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reel offline ")
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name).resolve()
        (home/".ssh").mkdir()
        (home/".ssh/config").write_text("Host worker\n")
        # No real SSH executable on this PATH.
        for tool in ("python3", "ffprobe", "ffmpeg", "swiftc", "xcrun"):
            program = sys.executable if tool == "python3" else shutil.which(tool)
            if program:
                (home/tool).symlink_to(program)
        ssh = home/"ssh"
        ssh.write_text('''#!/usr/bin/env python3
import os, shlex, sys
from pathlib import Path
assert sys.argv[-2] == "worker"
assert "-oStrictHostKeyChecking=yes" in sys.argv
assert "-oBatchMode=yes" in sys.argv
Path.home().joinpath("connected").touch()
args = shlex.split(sys.argv[-1])
os.execvp(args[0], args)
''')
        ssh.chmod(0o700)
        self.env = dict(os.environ, HOME=str(home), PATH=str(home),
                        PYTHONPATH=str(Path(PIL.__file__).resolve().parents[1]))
        for source in S.glob("*.py"):
            if source.name != "timeline.py":
                shutil.copy(source, home/source.name)
        # Keep the actual engine blocked until after the submit command exits.
        (home/"timeline.py").write_text(f'''import os, sys, time
from pathlib import Path
deadline = time.monotonic() + 15
while not (Path.home()/"continue").exists():
    if time.monotonic() > deadline:
        sys.exit(2)
    time.sleep(.025)
os.execv(sys.executable, [sys.executable, "-B", {str(S/"timeline.py")!r}, *sys.argv[1:]])
''')
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=128x128:r=30:d=0.3",
                        "-c:v", "libx264", str(home/"private input.mp4")], check=True)
        project = dict(version=2, width=128, height=128, name="Secret title", clips=[
            dict(id="original", kind="video", path="private input.mp4", at=0, duration=.3, track=0),
            dict(id="text", kind="text", text="Hello", caption=True, at=0, duration=.3, track=1, fontSize=20)])
        (home/"project.json").write_text(json.dumps(project))
        self.submit = ["submit", "project.json", "--receipt", "ticket.json", "--size", "96x96"]

    def cli(self, *args, error=False):
        result = subprocess.run([sys.executable, "-B", str(S/"cloud.py"), "--ssh", "worker",
                                 "--remote-script", str(self.home/"timeline.py"), *args],
                                env=self.env, cwd=self.home, timeout=12, capture_output=True, text=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_preview_and_policy(self):
        self.cli(*self.submit, error=True)
        preview = self.cli(*self.submit, "--dry-run")
        self.assertEqual(len(preview["uploads"]), 1)
        self.assertNotIn("private", str(preview["remote_project"]))
        self.assertNotIn("Secret title", str(preview["remote_project"]))
        self.assertFalse((self.home/"ticket.json").exists())
        self.assertFalse((self.home/"connected").exists())
        (self.home/"ticket.json").write_text("existing")
        self.cli(*self.submit, "--allow-upload", error=True)
        self.assertFalse((self.home/"connected").exists())
        self.assertEqual((self.home/"ticket.json").read_text(), "existing")
        bad = dict(host="worker", script=str(self.home/"timeline.py"), job="../other")
        (self.home/"bad.json").write_text(json.dumps(bad))
        self.cli("cleanup", "bad.json", "--confirm", "../other", error=True)
        self.assertFalse((self.home/"connected").exists())

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_detach_status_retrieve_cleanup(self):
        started = self.cli(*self.submit, "--allow-upload")
        key = started["job"]
        workspace = self.home/".reel-studio-cloud"/key
        self.assertEqual(started["state"], "running")
        self.assertEqual(self.cli("status", "ticket.json")["state"], "running")
        self.assertNotIn("private input", (workspace/"project.json").read_text())
        self.cli("cleanup", "ticket.json", "--confirm", key, error=True)
        self.cli("retrieve", "ticket.json", "--out", "new", error=True)
        (self.home/"continue").touch()
        for _ in range(300):
            state = json.loads((workspace/"status.json").read_text())
            if state["state"] != "running":
                break
            time.sleep(.1)
        self.assertEqual(state["state"], "done", (workspace/"worker.log").read_text())
        result = self.cli("retrieve", "ticket.json", "--out", "new")
        self.assertEqual(Path(result["export"]).stat().st_size, state["bytes"])
        output = self.home/"new"
        self.assertIn("Hello", (output/"captions.srt").read_text())
        project = json.loads((output/"project.json").read_text())
        self.assertEqual(project["name"], "Secret title")
        self.assertEqual(project["width"], 96)
        self.assertEqual((output/project["clips"][0]["path"]).resolve(), self.home/"private input.mp4")
        self.cli("retrieve", "ticket.json", "--out", "new", error=True)
        self.cli("cleanup", "ticket.json", "--confirm", "other", error=True)
        self.assertTrue(workspace.exists())
        self.assertEqual(self.cli("cleanup", "ticket.json", "--confirm", key)["state"], "removed")
        self.assertFalse(workspace.exists())
        self.assertTrue((output/"export.mp4").exists())
