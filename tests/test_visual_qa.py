"""Small offline H.264 fixtures and timeline geometry checks for visual_qa."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import visual_qa as qa


class VisualReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="picture checks ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.video = cls.root/"finished edit.mp4"
        filters = ("testsrc2=s=160x96:r=30:d=1.5,drawbox=w=iw:h=ih:c=white:t=fill:enable=eq(n\\,10)",
                   "testsrc2=s=160x96:r=30:d=2,trim=end_frame=1,tpad=stop=59:stop_mode=clone",
                   "testsrc2=s=160x96:r=30:d=2,boxblur=9:3")
        channels = [f"{fx}[v{i}]" for i, fx in enumerate(filters)]
        for color in ("black", "0x141414", "white", "gray"):
            channels.append(f"color=s=160x96:r=30:d=1:c={color}[v{len(channels)}]")
        graph = ";".join(channels)+";"+"".join(f"[v{i}]" for i in range(len(channels)))+"concat=n=7:v=1:a=0"
        subprocess.run(["ffmpeg", "-v", "error", "-filter_threads", "1", "-f", "lavfi", "-i", graph,
                        "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", str(cls.video)], check=True)
        cls.out = cls.root/"evidence"
        cls.result = qa.analyze(cls.video, out=cls.out)
        cls.issues = {i["code"]: i for i in cls.result["issues"]}

    def test_scans_export(self):
        self.assertEqual(self.result["status"], "review")
        self.assertEqual(self.result["duration"], 9.5)
        self.assertEqual(self.result["samples"], 285)
        for code, t in (("freeze", 2), ("blur", 4), ("black", 6), ("dark", 7), ("highlights", 8), ("flat", 9)):
            with self.subTest(code=code):
                item = self.issues[code]
                self.assertLessEqual(item["start"], t)
                self.assertGreater(item["end"], t)
                self.assertTrue(item["evidence"])
                self.assertTrue(0 < item["confidence"] <= 1)
        self.assertEqual((self.issues["black"]["start"], self.issues["black"]["end"]), (5.5, 6.5))

    def test_flash_evidence_is_the_actual_frame(self):
        item = self.issues["flash"]
        self.assertAlmostEqual(item["start"], 10/30, places=5)
        self.assertAlmostEqual(item["end"], 11/30, places=5)
        with Image.open(self.out/item["image"]) as frame:
            self.assertLessEqual(max(frame.size), 420)
            self.assertGreater(frame.convert("L").getextrema()[0], 240)
        text = (self.out/"report.json").read_text()
        self.assertEqual(json.loads(text), self.result)
        self.assertNotIn(str(self.root), text)

    def test_actual_gap_and_colliding_titles(self):
        base = dict(kind="text", duration=1, track=1, fontSize=14, text="NOTE")
        plan = dict(version=2, width=160, height=96, fps=30,
                    clips=[dict(id="v1", kind="video", path=self.video.name, at=0, duration=1, track=0),
                           dict(id="v2", kind="video", path=self.video.name, at=31/30, duration=8+14/30, track=0),
                           dict(base, id="a", at=2), dict(base, id="b", at=2, track=2),
                           dict(base, id="edge", at=3, y=.86), dict(base, id="cut", at=4, x=.99),
                           dict(base, id="hidden", at=2, x=.99, track=3)], trackSettings={"3": {"hidden": True}})
        file = self.root/"timeline.json"
        original = json.dumps(plan)
        file.write_text(original)
        issues = qa.analyze(self.video, file)["issues"]
        self.assertEqual(file.read_text(), original)
        layout = {i["code"]: i for i in issues}
        self.assertNotIn("duration_mismatch", layout)
        self.assertEqual(layout["visual_gap"]["evidence"]["frames"], 1)
        self.assertEqual(layout["title_collision"]["clipId"], "b")
        self.assertEqual(layout["title_collision"]["evidence"]["otherClipId"], "a")
        self.assertEqual(layout["title_clipped"]["clipId"], "cut")
        self.assertEqual(layout["title_unsafe"]["clipId"], "edge")
        self.assertNotIn("hidden", [i.get("clipId") for i in issues])

    def test_text_cards_count_as_picture_and_skip_freeze(self):
        plan = dict(version=2, width=160, height=96, fps=30,
                    clips=[dict(id="card", kind="text", duration=8, track=0, fontSize=15,
                                text="PRIVATE", at=0)])
        report = qa.analyze(self.video, plan)
        codes = {i["code"] for i in report["issues"]}
        self.assertIn("duration_mismatch", codes)
        self.assertNotIn("visual_gap", codes)
        self.assertNotIn("freeze", codes)
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_animated_and_rotated_bounds(self):
        clip = dict(kind="text", at=0, duration=2, track=1, text="HELLO", fontSize=18,
                    keyframes=[dict(t=2, x=.9)])
        a = qa.title_bounds(clip, 320, 320, 0)
        b = qa.title_bounds(clip, 320, 320)
        self.assertAlmostEqual(b[0]-a[0], .2)
        c = qa.title_bounds(dict(clip, rotation=90), 320, 320)
        self.assertAlmostEqual(a[2]-a[0], c[3]-c[1])

    def test_missing_and_invalid_video_or_output(self):
        with self.assertRaises(FileExistsError):
            qa.analyze(self.video, out=self.out)
        malformed = self.root/"not a video.mp4"
        malformed.write_bytes(b"hello")
        with self.assertRaises(ValueError):
            qa.analyze(malformed, out=self.root/"invalid")
        self.assertFalse((self.root/"invalid").exists())
        with self.assertRaises(FileNotFoundError):
            qa.analyze(self.root/"missing.mp4")

    def test_bounds_and_priority(self):
        checks = qa._Findings()
        for i in range(500):
            checks.add(qa._issue("dark", i, i+1, "info", .75, "", {}))
        checks.add(qa._issue("title_clipped", 502, 503, "error", .9, "", {}))
        issues, summary = checks.finish()
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["total"], 501)
        self.assertEqual(issues[-1]["code"], "title_clipped")
        self.assertEqual(len(issues), qa._MAX_ISSUES)


if __name__ == "__main__":
    unittest.main()
