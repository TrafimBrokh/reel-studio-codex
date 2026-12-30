"""Exercise the installed-style CLI from outside the source tree, entirely offline."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

CLI = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/competitors.py"


class CompetitorEvidence(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.assets = self.root / "source files"
        self.assets.mkdir()
        # Two winners per owner, one shared median control each. Only brew uses "save".
        (self.root / "posts.csv").write_text(
            "handle,views,likes,comments,type,caption,url\n"
            "brew,900,2,1,Video,Save this,https://www.instagram.com/reel/demo1/?ref=tracking\n"
            "brew,600,8,2,Video,Save this,https://www.tiktok.com/@brew/video/1234567890123456789\n"
            "brew,100,4,1,Video,,https://www.youtube.com/shorts/DemoCl1p_02?ref=tracking\n"
            "brew,80,40,5,Video,,\nbrew,20,1,0,Video,,\n"
            "foam,400,9,1,Video,,https://www.youtube.com.evil.invalid/shorts/DemoCl1p_03\n"
            "foam,150,8,1,Video,,\nfoam,100,5,1,Video,,\n"
            "foam,20,2,1,Video,,\nfoam,10,1,0,Video,,\n", encoding="utf-8")

    def cli(self, name, *args, media=None, error=False):
        cmd = [sys.executable, "-B", str(CLI), "--dataset", "posts.csv", "--metric", "views",
               "--niche", "coffee", "--out", name, *args]
        if media is not None:
            path = self.assets / "manifest.json"
            path.write_text(json.dumps(media), encoding="utf-8")
            cmd.extend(["--media", str(path.relative_to(self.root))])
        run = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=30)
        out = self.root / name
        if error:
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertNotIn("Traceback", run.stderr)
            self.assertFalse(out.exists())
            return
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads((out / "report.json").read_text(encoding="utf-8"))

    def test_patterns_count_owners_once_and_index_only_selected_rows(self):
        report = self.cli("research", "--winners-per-account", "2")
        cards = report["pairs"]
        self.assertEqual(sorted((c["standout"]["row"], c["typical"]["row"]) for c in cards),
                         [(1, 3), (2, 3), (6, 8), (7, 8)])
        self.assertEqual(report["summary"]["pairs"], 4)
        accounts = {a["ownerUsername"]: a for a in report["accounts"]}
        self.assertEqual(set(accounts), {"brew", "foam"})
        views, engagement = accounts["brew"]["views"], accounts["brew"]["engagement"]
        self.assertEqual((views["best_row"], views["median"]), (1, 100))
        self.assertEqual((engagement["best_row"], engagement["median"]), (4, 5))
        patterns = {(p["category"], p["label"]): p for p in report["patterns"]}
        self.assertNotIn(("caption keyword", "save"), patterns)
        reel = patterns["format", "reel"]
        self.assertEqual(reel["rows"], [1, 6])
        self.assertEqual(reel["typical_rows"], [3, 8])

        out = self.root / "research"
        evidence = out / "evidence"
        index = (evidence / "index.md").read_text(encoding="utf-8")
        self.assertIn("evidence/index.md", (out / "brief.md").read_text(encoding="utf-8"))
        names = {f"row-{i}.md" for i in [1, 2, 3, 6, 7, 8]}
        self.assertEqual({p.name for p in evidence.glob("row-*.md")}, names)
        for name in names:
            self.assertIn(name, index)
        control = (evidence / "row-3.md").read_text(encoding="utf-8")
        for winner in (1, 2):
            self.assertIn(f"](row-{winner}.md)", control)
        self.assertNotIn("](row-6.md)", control)
        for row, url in [(1, "https://www.instagram.com/reel/demo1/"),
                         (2, "https://www.tiktok.com/@brew/video/1234567890123456789"),
                         (3, "https://www.youtube.com/watch?v=DemoCl1p_02")]:
            self.assertIn(url, (evidence / f"row-{row}.md").read_text(encoding="utf-8"))
        for path in [out / "report.json", *out.rglob("*.md")]:
            text = path.read_text(encoding="utf-8")
            for value in ("tracking", "evil.invalid", str(self.root)):
                self.assertNotIn(value, text)

    def test_full_reuses_control_media_and_keeps_late_evidence_separate(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=90x160:r=10:d=6",
            "-vf", "drawbox=color=lime:t=fill:enable='gte(t,3)'", "-c:v", "libx264",
            "control clip.mp4",
        ], check=True, cwd=self.assets, timeout=15)
        (self.assets / "control.srt").write_text(
            "1\n00:00:00,100 --> 00:00:01,000\nWhy now?\n\n"
            "2\n00:00:04,000 --> 00:00:05,000\nФинал.\n", encoding="utf-8")
        media = {"3": {"clip": "control clip.mp4", "transcript": "control.srt"}}
        default = self.cli("opening", "--top", "1", media=media)
        card, = default["pairs"]
        control = card["typical"]
        self.assertEqual(control["opening"]["text"], "Why now?")
        self.assertTrue((self.root / "opening" / control["frames"]["sheet"]).is_file())
        self.assertTrue(all(t < 3 for t in control["frames"]["times"]))
        self.assertFalse(control.get("transcript"))
        self.assertFalse(control.get("timeline"))

        full = self.cli("full", "--top", "1", "--winners-per-account", "2", "--full", media=media)
        first, second = full["pairs"]
        control = first["typical"]
        self.assertEqual(control, second["typical"])
        self.assertFalse(full["patterns"])
        self.assertEqual(control["opening"]["text"], "Why now?")
        out = self.root / "full"
        transcript = control["transcript"]
        cues = json.loads((out / transcript["file"]).read_text(encoding="utf-8"))
        self.assertEqual(transcript["cue_count"], 2)
        self.assertEqual([cue["text"] for cue in cues], ["Why now?", "Финал."])
        timeline = control["timeline"]
        self.assertTrue((out / timeline["sheet"]).is_file())
        samples = timeline["samples"]
        self.assertGreater(samples[-1]["time"], 3)
        self.assertEqual(self.dominant(out / samples[0]["file"]), 0)
        self.assertEqual(self.dominant(out / samples[-1]["file"]), 1)
        page = (out / "evidence/row-3.md").read_text(encoding="utf-8")
        for path in [transcript["file"], timeline["sheet"], *(s["file"] for s in samples)]:
            self.assertIn(f"](../{path})", page)

    @staticmethod
    def dominant(path):
        with Image.open(path) as image:
            rgb = image.convert("RGB").getpixel((image.width // 2, image.height // 2))
            return rgb.index(max(rgb))

    def test_slides_follow_manifest_order(self):
        names = ["z.jpg", "middle.webp", "a.png"]
        for name, color in zip(names, ["red", "lime", "blue"]):
            Image.new("RGB", (90, 160), color).save(self.assets / name)
        report = self.cli("gallery", "--top", "1", media={"1": {"slides": names}})
        slides = report["pairs"][0]["standout"]["slides"]
        out = self.root / "gallery"
        self.assertTrue((out / slides["sheet"]).is_file())
        self.assertEqual([s["index"] for s in slides["samples"]], [1, 2, 3])
        self.assertEqual([self.dominant(out / s["file"]) for s in slides["samples"]], [0, 1, 2])
        page = (out / "evidence/row-1.md").read_text(encoding="utf-8")
        for item in slides["samples"]:
            self.assertIn(f"](../{item['file']})", page)

    def test_limit_counts_accounts_before_winners(self):
        data = ["handle,views"]
        for account in range(31):
            scores = range(11, 0, -1) if account == 0 else (3, 2, 1)
            data.extend(f"owner{account},{score}" for score in scores)
        (self.root / "posts.csv").write_text("\n".join(data), encoding="utf-8")
        report = self.cli("maximum", "--top", "30", "--winners-per-account", "5")
        owners = [card["standout"]["ownerUsername"] for card in report["pairs"]]
        self.assertEqual(len(set(owners)), 30)
        self.assertEqual(owners.count("owner0"), 5)
        self.assertEqual(len(owners), 34)

    def test_invalid_limits_and_slide_paths_fail_before_output(self):
        for option, value in [("--winners-per-account", "0"), ("--winners-per-account", "6"),
                              ("--top", "31")]:
            with self.subTest(option=option, value=value):
                self.cli("rejected", option, value, error=True)
        Image.new("RGB", (4, 4), "red").save(self.root / "outside.png")
        (self.assets / "escape.png").symlink_to(self.root / "outside.png")
        Image.new("RGB", (4, 4), "blue").save(self.assets / "inside.png")
        for slides in [[], ["inside.png"] * 21, ["../outside.png"], ["escape.png"],
                       ["https://example.invalid/a.png"]]:
            with self.subTest(slides=slides):
                self.cli("rejected", media={"1": {"slides": slides}}, error=True)


if __name__ == "__main__":
    unittest.main()
