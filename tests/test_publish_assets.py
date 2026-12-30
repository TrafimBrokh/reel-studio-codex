"""Private handoff from a chosen synthetic cover to local publication drafts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from publish_assets import copy_kit, copy_selection, verify_kit


class PublishAssets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="reel package ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.kit = self.root / "kit"
        self.out = self.root / "delivery"
        (self.root / "speech.txt").write_text("Long exposures capture the moving clouds.", encoding="utf-8")

    def cli(self, name, *args, fail=False):
        result = subprocess.run([sys.executable, "-B", SCRIPTS / name, *args], cwd=self.root, timeout=30,
                                capture_output=True, encoding="utf-8")
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def select(self):
        Image.new("RGB", (1080, 1920), "#405060").save(self.root / "frame-01.png")
        recipe = dict(coverVersion=1, title="Clouds", series="Day 4",
                      variants=[dict(style="minimal", at=0.25, frame="frame-01.png")])
        (self.root / "source.json").write_text(json.dumps(recipe), encoding="utf-8")
        self.cli("covers.py", "--source", "source.json", "--out", "variants")
        self.cli("cover_select.py", "variants/covers.json", "--style", "minimal", "--out", "selected",
                 "--reason", "Clear sky above the trees")
        return self.root / "selected"

    def test_selected_cover_and_calendar_travel_only_with_expected_drafts(self):
        selected = self.select()
        (selected / "extra.txt").write_text("Keep local")
        decision = copy_selection(selected, self.root / "approved")
        self.assertEqual({p.name for p in (self.root / "approved").iterdir()}, {"cover.png", "decision.json"})
        self.cli("publish_kit.py", "--script", "speech.txt", "--cover", "approved", "--out", "kit",
                 "--start", "2027-01-03T10:00", "--timezone", "Europe/London", "--phase", "launch",
                 "--launch-date", "2027-01-03", "--cta-keyword", "SKY")
        (self.kit / "extra.txt").write_text("Keep local")
        kit = copy_kit(self.kit, self.out)
        self.assertEqual(kit["cover"], decision)
        self.assertEqual(verify_kit(self.out), kit)
        self.assertIs(kit["published"], False)
        self.assertFalse((self.out / "extra.txt").exists())
        self.assertEqual((self.out / "cover.png").read_bytes(), (selected / "cover.png").read_bytes())
        self.assertEqual((self.out / "calendar.ics").read_bytes(), (self.kit / "calendar.ics").read_bytes())
        with self.assertRaises(FileExistsError):
            copy_kit(self.kit, self.out)
        self.assertEqual(verify_kit(self.out), kit)
        for file in ("cover.png", "kit.md", "publications.md", "calendar.ics", "01-youtube.txt"):
            with self.subTest(file=file):
                path = self.kit / file
                saved = path.read_bytes()
                path.write_bytes(saved + b"\r\nMETHOD:REQUEST\r\n")
                with self.assertRaises(ValueError):
                    copy_kit(self.kit, self.root / "tampered")
                self.assertFalse((self.root / "tampered").exists())
                path.write_bytes(saved)

    def test_stale_review_and_external_draft_are_rejected(self):
        self.cli("publish_kit.py", "--script", "speech.txt", "--script", "speech.txt",
                 "--phase", "prelaunch", "--out", "kit")
        kit = verify_kit(self.kit)
        self.assertFalse(kit["review"]["ready_for_review"])
        self.assertEqual(len(kit["posts"]), 6)
        manifest = self.kit / "kit.json"
        saved = manifest.read_bytes()
        for change in (lambda obj: obj["review"].update(ready_for_review=True),
                       lambda obj: obj["posts"][0].update(file="../speech.txt"),
                       lambda obj: obj["posts"][0].update(custom_description={"extra": "not a flag"}),
                       lambda obj: obj["posts"][0].update(primary_in_opening=1),
                       lambda obj: obj.update(source={"extra": "not a source"}),
                       lambda obj: obj.update(edit=dict(seconds=1, caption_count=0, matches_script=1)),
                       lambda obj: obj.update(published=True)):
            data = json.loads(saved)
            change(data)
            manifest.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                copy_kit(self.kit, self.out)
            self.assertFalse(self.out.exists())
        manifest.write_bytes(saved)
        caption = self.kit / "02-instagram.txt"
        caption.rename(self.root / "outside.txt")
        caption.symlink_to(self.root / "outside.txt")
        with self.assertRaises(ValueError):
            verify_kit(self.kit)

    def test_cover_not_applied_to_multiple_sources_or_after_image_change(self):
        selected = self.select()
        args = ["--script", "speech.txt", "--cover", selected, "--out", self.kit]
        self.cli("publish_kit.py", *args, "--script", "speech.txt", fail=True)
        self.assertFalse(self.kit.exists())
        Image.new("RGB", (1080, 1920), "#fefefe").save(selected / "cover.png")
        self.cli("publish_kit.py", *args, fail=True)
        self.assertFalse(self.kit.exists())


if __name__ == "__main__":
    unittest.main()
