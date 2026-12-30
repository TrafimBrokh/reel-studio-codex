"""Offline CLI integration for motion timed to an exact line of edited speech."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import hyperframes


class LineMotion(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.words = self.root / "edited words.json"
        self.out = self.root / "new motion"

    def transcript(self, text, *starts):
        rows = [dict(word=word, start=round(start + i * .2, 3), end=round(start + i * .2 + .15, 3))
                for start in starts for i, word in enumerate(text.split())]
        self.words.write_text(json.dumps({"words": rows}), encoding="utf-8")

    def cli(self, line, *args, fails=False):
        cmd = [sys.executable, "-B", str(SCRIPTS / "line_motion.py"), "--words", self.words.name,
               "--line", line, "--out", self.out.name, *map(str, args)]
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=60)
        if fails:
            self.assertNotEqual(result.returncode, 0, cmd)
            self.assertIn("error:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / result.stdout.strip()).resolve(), self.out.resolve())
        return (json.loads((self.out / "line.json").read_bytes()),
                json.loads((self.out / "animation.json").read_bytes()))

    def test_comparison_is_visible_on_both_beats_in_a_copy_of_the_edit(self):
        sentence = "Exports fell from 45 seconds to 18 seconds"
        self.transcript(sentence, 1.11)
        project = self.root / "edit.json"
        edit = dict(version=2, fps=25, clips=[
            dict(kind="text", id="base", text="Export", at=0, duration=5, track=0),
            dict(kind="text", id="speech", caption=True, text="Here", at=1, duration=3, track=3),
        ], trackSettings={"1": {"hidden": True}})
        project.write_text(json.dumps(edit))
        line, spec = self.cli(sentence, "--mode", "compare", "--beat", "45 seconds",
                              "--beat", "18 seconds", "--offline", "--width", 720, "--project", project)
        self.assertEqual((line["mode"], line["at"], spec["fps"], spec["width"]), ("compare", 1.12, 25, 720))
        self.assertEqual([(b["text"], b["cue"]) for b in line["beats"]],
                         [("45 seconds", .6), ("18 seconds", 1.2)])
        self.assertEqual(json.loads(project.read_bytes()), edit)
        updated = json.loads((self.out / "project.json").read_bytes())
        hyperframes.validate(updated, self.out)
        clip = updated["clips"][-1]
        self.assertEqual((clip["at"], clip["track"], clip["volume"], clip["duration"]),
                         (line["at"], 2, 0, spec["duration"]))
        movie = self.out / clip["path"]
        hyperframes.verify(movie, spec)
        raw = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(movie), "-vf", "scale=90:160:flags=area",
            "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"
        ], timeout=30)
        size = 90 * 160
        self.assertEqual(len(raw), round(spec["duration"] * 25) * size)
        # Check actual picture changes across the reveal windows at frames 15 and 30.
        for cue in (15, 30):
            before = raw[(cue - 1) * size:cue * size]
            after = raw[(cue + 10) * size:(cue + 11) * size]
            self.assertGreater(sum(abs(a - b) for a, b in zip(before, after)), 500)

    def test_phrase_requires_occurrence_and_escapes_transcript(self):
        sentence = "One <script> at a time"
        self.transcript(sentence, 0, 3)
        self.cli(sentence, "--html-only", fails=True)
        self.assertFalse(self.out.exists())
        line, spec = self.cli(sentence, "--html-only", "--occurrence", 2, "--fps", 24)
        self.assertEqual((line["mode"], line["at"], spec["fps"]), ("phrase", 3, 24))
        self.assertEqual(line["line"], sentence)
        page = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>", page)
        self.assertTrue((self.out / "animation.md").is_file())
        self.assertFalse((self.out / "insert.mp4").exists())
        for path in (self.out, *self.out.rglob("*")):
            self.assertEqual(path.stat().st_mode & 0o077, 0, path)
        self.cli(sentence, "--html-only", "--occurrence", 1, fails=True)
        self.assertEqual(json.loads((self.out / "line.json").read_bytes()), line)

    def test_progress_assets_survive_replay_without_transcript(self):
        sentence = "From 20% to 75%"
        self.transcript(sentence, 2)
        _, spec = self.cli(sentence, "--mode", "progress", "--beat", "20%", "--beat", "75%", "--html-only")
        assets = [Path(layer["file"]) for layer in spec["layers"] if layer["kind"] == "image"]
        self.assertTrue(assets)
        self.words.unlink()
        copy = self.root / "replay"
        subprocess.run([sys.executable, "-B", str(SCRIPTS / "hyperframes.py"), "compose", "--spec",
                        str(self.out / "animation.json"), "--html-only", "--out", str(copy)],
                       cwd=self.root, check=True, capture_output=True, timeout=30)
        for asset in assets:
            self.assertEqual(asset.parent, Path("assets"))
            with Image.open(copy / asset) as image:
                self.assertEqual(image.format, "PNG")
                image.verify()

    def test_steps_use_ordered_spoken_phrases(self):
        sentence = "Wash then dry then fold"
        self.transcript(sentence, .4)
        for args in (("--mode", "steps", "--beat", "fold", "--beat", "Wash"),
                     ("--mode", "steps", "--beat", "Wash", "--beat", "iron"),
                     ("--beat", "Wash"), ("--mode", "compare")):
            with self.subTest(args=args):
                self.cli(sentence, "--html-only", *args, fails=True)
                self.assertFalse(self.out.exists())
        line, spec = self.cli(sentence, "--mode", "steps", "--beat", "Wash", "--beat", "dry",
                              "--beat", "fold", "--html-only")
        beats = [(beat["text"], beat["cue"]) for beat in line["beats"]]
        self.assertEqual(beats, [("Wash", 0), ("dry", .4), ("fold", .8)])
        labels = [(layer["text"], layer["cue"]) for layer in spec["layers"] if layer["kind"] == "text"]
        self.assertEqual(labels, beats)


if __name__ == "__main__":
    unittest.main()
