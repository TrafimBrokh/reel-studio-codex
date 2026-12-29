"""Offline smoke tests. Run python3 -B -m unittest discover -s tests."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from reel import kept, probe, spans_for
from captions import remap


class Timeline(unittest.TestCase):
    def test_intersections(self):
        cues = [(2, 5, "a"), (20, 45, "b"), (50, 85, "c"), (90, 92, "d")]
        self.assertEqual(remap(cues, [(10, 30), (40, 50), (86, 100)]),
                         [(10, 25, "b"), (34, 36, "d")])

    def test_guardrails(self):
        self.assertEqual(kept([(0, 3)], 3, .1), [[0, 3]])
        for keep in ([], [[0, 2], [1, 3]], [[0, 4]], [[1, 1]]):
            with self.assertRaises(ValueError):
                spans_for({"keep": keep}, 3)
        with self.assertRaises(ValueError):
            remap([(1, 4, "a"), (2, 5, "b")], [(0, 6)])


class Smoke(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def cli(self, *args, succeeds=True):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS/"reel.py"), *args],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)

    def make_source(self, audio=True):
        cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=180x320:r=30:d=3"]
        if audio:
            cmd += ["-f", "lavfi", "-i",
                    r"aevalsrc=0.1*sin(2400*t)*not(between(t\,1\,2)):s=48000:d=3", "-c:a", "aac"]
        subprocess.run(cmd + ["-c:v", "libx264", "Вход 1.mp4"], check=True, cwd=self.root)
        self.cli("plan", "Вход 1.mp4", "-o", "plan.json")

    def test_edit(self):
        self.make_source()
        plan = json.loads((self.root/"plan.json").read_text())
        self.assertEqual(spans_for(plan, 3), [(0, 33), (57, 90)])
        (self.root/"raw.srt").write_text("1\n00:00:02,100 --> 00:00:02,800\nТекст\n")
        self.cli("render", "plan.json", "--captions", "raw.srt", "-o", "out")
        out = self.root/"out"
        info = probe(out/"export.mp4")
        self.assertAlmostEqual(info["duration"], 2.2, places=2)
        self.assertAlmostEqual(info["audio_duration"], 2.2, places=2)
        self.assertIn("00:00:01,300 --> 00:00:02,000", (out/"captions.srt").read_text())
        self.cli("render", "plan.json", "-o", "out", succeeds=False)
        self.cli("review", "out/export.mp4", "--plan", "out/plan.json", "-o", "check")
        frames = json.loads((self.root/"check/review.json").read_text())["frames"]
        self.assertTrue(any(1.0666 <= f["seconds"] <= 32/30 for f in frames))
        self.assertTrue(any(f["seconds"] == 1.1 for f in frames))
        self.assertAlmostEqual(frames[-1]["seconds"], 65/30, places=4)

    def test_no_audio(self):
        self.make_source(audio=False)
        self.cli("render", "plan.json", "--size", "320x180", "-o", "out")
        info = probe(self.root/"out/export.mp4")
        self.assertEqual((info["width"], info["height"], info["audio"]), (320, 180, None))
        self.assertEqual(info["duration"], 3)
        self.cli("cover", "Вход 1.mp4", "--at", "1.5", "-o", "cover.png")
        self.assertTrue((self.root/"cover.png").read_bytes().startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
