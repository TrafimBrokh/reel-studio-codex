"""Offline tests for local scene retrieval and scene cuts."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from scenes import intervals, rank


class SceneSearch(unittest.TestCase):
    def test_intervals(self):
        parts = list(intervals(9, [.02, 2, 2.01, 8.95], 3))
        self.assertEqual(parts[0], (0, 2))
        self.assertEqual(parts[-1][-1], 9)
        self.assertTrue(all(0 < end-start <= 3 for start, end in parts))
        self.assertTrue(all(a[1] == b[0] for a, b in zip(parts, parts[1:])))

    def test_visual_alias_and_words(self):
        data = [{"labels": ["phone"], "ocr": "Reel Studio", "speech": "Мой завтрак"}]
        for query in ("телефон", "телефоном", "смартфон", "phone"):
            self.assertEqual(rank(data, query)[0]["matched"], ["visual"])
        self.assertEqual(rank(data, "studio завтрак")[0]["matched"], ["ocr", "speech"])
        self.assertFalse(rank(data, "завтрак", "visual"))
        self.assertFalse(rank(data, "ужин", "speech"))
        self.assertFalse(rank(data, "Reel собака"))
        self.assertTrue(rank(data, "Reel собака", match_any=True))

    def cli(self, *args, succeeds=True):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS/"scenes.py"), *args],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        return result.stdout

    def test_cut_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"тест 1.mp4"
            folder = Path(temp)/"index"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x180:d=1",
                            "-f", "lavfi", "-i", "color=blue:s=320x180:d=2", "-filter_complex",
                            "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-c:v", "libx264",
                            str(path)], check=True)
            self.cli("index", path, "--no-vision", "--out", folder)
            index = json.loads((folder/"index.json").read_text())
            self.assertEqual([s["start"] for s in index["scenes"]], [0.0, 1.0])
            self.assertTrue(all((folder/s["thumbnail"]).is_file() for s in index["scenes"]))
            self.cli("index", path, "--no-vision", "--out", folder, succeeds=False)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swift"), "Requires Apple Vision")
    def test_vision_on_generated_clips(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            folder = work/"index"
            for name, title, background in [("title", "Reel Studio", "#0B1119"),
                                            ("format", "9:16", "#EAEFFF")]:
                subprocess.run([sys.executable, "-B", str(SCRIPTS/"animate.py"),
                                "--value", title, "--label", "Test clip", "--duration", "1",
                                "--background", background, "--out", str(work/f"{name}.mp4")],
                               check=True, stdout=subprocess.DEVNULL)
            (work/"clips.txt").write_text("file title.mp4\nfile format.mp4\n", encoding="utf-8")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "concat", "-i", "clips.txt",
                            "-c", "copy", "joined.mp4"], cwd=work, check=True)
            self.cli("index", work/"joined.mp4", work/"format.mp4", "--out", folder)
            hits = json.loads(self.cli("search", folder, "Reel Studio", "--field", "ocr", "--json"))
            self.assertTrue(hits)
            self.assertAlmostEqual(hits[0]["end"], 1.0, places=2)
            similar = json.loads(self.cli("search", folder, "--similar", "s00003", "--json"))
            self.assertEqual(similar[0]["id"], "s00002")


if __name__ == "__main__":
    unittest.main()
