"""One-command local montage with synthetic files and source-timed SRT."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import auto_edit
from captions import read_srt, write_srt
from project import validate


class AutoEditTests(unittest.TestCase):
    def test_brief_and_visual_evidence(self):
        layout, fields = auto_edit.requests('Тема «15 секунд», исключи «стоп», заверши кадром «прыжок»')
        self.assertNotIn("15 секунд", layout)
        self.assertEqual(auto_edit.requests("30 seconds, finish with pouring.")[1]["ending"], "pouring")
        self.assertEqual(fields, dict(topic="15 секунд", exclude=["стоп"], ending="прыжок"))
        shots = [dict(labels=[], path="jumping.mov", speech="", ocr=""),
                 dict(labels=["jumping"], path="take 2.mp4", speech="", ocr="")]
        hits = auto_edit.visual_hits(shots, "jumping")
        self.assertEqual([s["path"] for s in hits], ["take 2.mp4"])
        self.assertEqual(hits[0]["matched"], ["visual"])
        self.assertEqual(auto_edit.visual_hits(shots, "missing"), [])

    def invoke(self, *args, success=True):
        result = subprocess.run([sys.executable, "-B", S/"auto_edit.py", *args, "--no-render", "--basic"],
                                capture_output=True, text=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result.stderr

    def video(self, path, audio=False):
        cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=blue:s=128x96:d={6 if audio else 2}"]
        if audio:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=16000:d=6", "-c:a", "aac"]
        subprocess.run(cmd + ["-threads", "1", "-c:v", "libx264", path], check=True)

    def test_dialogue_with_cutaways(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video, srt = root/"local source.mp4", root/"source.srt"
            extra, final = root/"coffee.mp4", root/"pouring.mp4"
            self.video(video, audio=True)
            self.video(extra)
            self.video(final)
            write_srt([(0, 20, "Um coffee starts here."), (22, 42, "Coffee starts here."),
                       (50, 66, "Our coffee sponsor."), (70, 100, "Coffee needs water."),
                       (105, 130, "Because coffee needs time."), (135, 150, "Other topic.")], srt, 25)
            out = root/"new edit"
            brief = '4 seconds, topic "coffee", exclude "sponsor", end with "pouring", 25 fps, title "Morning"'
            cmd = [video, "--srt", srt, "--brief", brief, "--broll", extra, "--broll", final,
                   "--size", "180x320", "-o", out]
            result = self.invoke(*cmd)
            self.assertIsNone(result["export"])
            self.assertLessEqual(result["seconds"], 4)
            self.assertTrue((out/"brief.json").is_file())
            data = json.loads((out/"project.json").read_bytes())
            self.assertEqual(data["fps"], 25)
            self.assertEqual((data["width"], data["height"]), (180, 320))
            self.assertTrue(all(not Path(c["path"]).is_absolute() for c in data["clips"] if "path" in c))
            clips = validate(data, out)["clips"]
            report = json.loads((out/"review.json").read_bytes())
            self.assertEqual(len(report["retakes"]), 1)
            self.assertTrue(report["retakes"][0][1]["selected"])
            self.assertEqual(report["excluded"], 1)
            self.assertEqual(report["ending"]["evidence"], ["filename"])
            self.assertEqual(report["broll"]["inserted"], 1)
            end = next(c for c in clips if c["id"] == "ending")
            self.assertEqual(end["volume"], 0)
            self.assertEqual(Path(end["path"]), final.resolve())
            self.assertAlmostEqual(end["at"]+end["duration"], result["seconds"])
            self.assertEqual(next(c["text"] for c in clips if c["id"] == "title"), "Morning")
            cues = list(read_srt(out/"captions.srt", 25))
            self.assertEqual([c[2] for c in cues],
                             ["Coffee starts here.", "Coffee needs water.", "Because coffee needs time."])
            self.assertEqual([(round(c["at"]*25), round((c["at"]+c["duration"])*25), c["text"])
                              for c in clips if c.get("caption")], cues)
            self.assertIn("fresh output", self.invoke(*cmd, success=False))
            self.assertEqual(json.loads((out/"project.json").read_bytes()), data)

    def test_multiple_recordings_and_no_speech(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a, b = root/"first.mp4", root/"second.mp4"
            self.video(a, audio=True)
            self.video(b, audio=True)
            sa, sb = a.with_suffix(".srt"), b.with_suffix(".srt")
            write_srt([(0, 30, "First claim."), (30, 60, "Because it matters.")], sa)
            write_srt([(0, 30, "Last result.")], sb)
            out = root/"dialogue"
            self.invoke(a, b, "--srt", sa, "--srt", sb, "--brief", "3 seconds, no captions", "-o", out)
            self.assertFalse((out/"captions.srt").exists())
            clips = json.loads((out/"project.json").read_bytes())["clips"]
            self.assertEqual([(Path(c["path"]).name, c["at"], c["duration"]) for c in clips],
                             [(a.name, 0, 2), (b.name, 2, 1)])
            self.assertIn("No topic match", self.invoke(a, "--srt", sa, "--brief", 'topic "absent"',
                                                      "-o", root/"none", success=False))
            self.assertFalse((root/"none").exists())
            attempts = root/"retakes.srt"
            write_srt([(0, 30, "Coffee stays warm."), (30, 55, "Um coffee stays warm."),
                       (55, 85, "Because heat stays inside.")], attempts)
            clean = root/"retakes"
            self.invoke(a, "--srt", attempts, "--brief", "4 seconds, no captions", "-o", clean)
            shots = json.loads((clean/"project.json").read_bytes())["clips"]
            self.assertEqual(len(shots), 2)
            self.assertLessEqual(shots[0]["offset"]+shots[0]["duration"], 1)
            self.assertGreaterEqual(shots[1]["offset"], 55/30)
            silent = root/"silent.mp4"
            self.video(silent)
            summary = self.invoke(silent, "--brief", "1 second, square, 24 fps", "-o", root/"fallback")
            self.assertEqual((summary["mode"], summary["seconds"]), ("director", 1))


if __name__ == "__main__":
    unittest.main()
