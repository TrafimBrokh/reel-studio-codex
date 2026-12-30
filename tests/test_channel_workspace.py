from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import channel_workspace as ws


class ChannelWorkspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/"New films"

    def test_project_roles_and_private_folder(self):
        info = ws.init(self.root, "Север", agents=True)
        self.assertEqual(len(info["agents"]), 4)
        guide = (self.root / "AGENTS.md").read_text()
        for name in ("reel-studio:producer", "reel-studio:library", "reel_researcher", "reel_librarian", "reel_reviewer"):
            self.assertIn(name, guide)
        self.assertEqual(ws.home(self.root), (self.root, "Север"))
        self.assertTrue((self.root/"marketing/research/_runs").is_dir())
        for role in info["agents"]:
            path = self.root/".codex/agents"/(role + ".toml")
            self.assertIn(f'name = "{role}"', path.read_text())
            self.assertIn("developer_instructions", path.read_text())
            self.assertFalse(path.stat().st_mode & 0o077)
        with self.assertRaises(FileExistsError):
            ws.init(self.root, "South")

    def test_brand_and_workspace_safety(self):
        file = self.root.parent/"brand.md"
        file.write_text("Proof on screen.")
        self.assertFalse(ws.init(self.root, "North", brand=file)["agents"])
        self.assertFalse((self.root/".codex").exists())
        self.assertFalse((self.root/"AGENTS.md").exists())
        self.assertEqual((self.root/"brand.md").read_text().strip(), file.read_text())
        for bad in ["../outside", "/tmp", ".", ""]:
            with self.assertRaises(ValueError):
                ws.episode(self.root, bad)
        path = self.root/"marketing/library"
        path.rmdir()
        path.symlink_to(self.root.parent)
        with self.assertRaises(ValueError):
            ws.home(self.root)
