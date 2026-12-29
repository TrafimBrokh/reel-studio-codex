"""Timeline recovery must preserve edits, source paths and non-standard fields."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import versions


class Versions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / "Test one.json"
        self.data = {"version": 2, "vendor": {"keep": True}, "clips": [
            {"id": "i", "kind": "video", "path": "media/shot 1.mp4", "at": 0, "duration": 3, "track": 0}]}
        self.raw = json.dumps(self.data, indent=4).encode()
        self.file.write_bytes(self.raw)

    def test_roundtrip_recovery(self):
        self.assertEqual(versions.list_versions(self.file), [])
        a = versions.snapshot(self.file, "Вступление", raw=self.raw)
        b = versions.snapshot(self.file, "Вступление")
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(versions.list_versions(self.file), [b, a])
        self.assertEqual(versions.load_version(self.file, a["id"]), self.data)
        self.file.write_text('{"version":2,"clips":[]}')
        changed = self.file.read_bytes()
        versions.restore(self.file, a["id"])
        self.assertEqual(self.file.read_bytes(), self.raw)
        rollback = versions.list_versions(self.file)[0]
        self.assertEqual(rollback["name"], "Before restore")
        versions.restore(self.file, rollback["id"])
        self.assertEqual(self.file.read_bytes(), changed)

    def test_missing_project_and_restore_as(self):
        sid = versions.snapshot(self.file, "A")["id"]
        self.file.unlink()
        dest = self.root/"alternate edit/new.json"
        versions.restore(self.file, sid, dest)
        data = json.loads(dest.read_bytes())
        self.assertEqual(data["vendor"], self.data["vendor"])
        self.assertEqual((dest.parent/data["clips"][0]["path"]).resolve(), self.root/"media/shot 1.mp4")
        with self.assertRaises(FileExistsError):
            versions.restore(self.file, sid, dest)
        versions.restore(self.file, sid)
        self.assertEqual(self.file.read_bytes(), self.raw)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            versions.snapshot(self.file, "  ")
        with self.assertRaises(ValueError):
            versions.load_version(self.file, "../../project")
        with self.assertRaises(ValueError):
            versions.snapshot(self.file, "Empty", b"{}")
        (self.root/".reel-studio").symlink_to(self.root)
        with self.assertRaises(ValueError):
            versions.snapshot(self.file, "linked")
        self.assertEqual(self.file.read_bytes(), self.raw)

    def test_cli(self):
        def run(action, *args):
            return json.loads(subprocess.check_output(
                [sys.executable, "-B", str(S/"versions.py"), action, str(self.file), *args]))
        saved = run("save", "--name", "Cut 1")
        self.assertEqual(run("list"), [saved])
        out = self.root/"another.json"
        self.assertEqual(run("restore", saved["id"], "--out", str(out)), {"project": str(out)})
        self.assertEqual(out.read_bytes(), self.raw)
