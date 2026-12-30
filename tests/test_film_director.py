"""Black-box checks with synthetic local picture and noise, no user media."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import film_director


class DirectorReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.montage = cls.root / "смена плана.mp4"
        cls.left = cls.root / "left.mp4"
        cls.tiny = cls.root / "one frame.mp4"
        cls.fast = cls.root / "six cuts.mp4"
        ff = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i"]
        h264 = ["-threads", "1", "-c:v", "libx264"]
        subprocess.run(ff + [
            "color=red:s=192x128:r=30:d=3[r];testsrc2=s=192x128:r=30:d=3[g];"
            "color=blue:s=192x128:r=30:d=4[b];[r][g][b]concat=n=3:v=1:a=0",
            "-f", "lavfi", "-i", "anoisesrc=d=3:seed=9:r=48000,adelay=3000,apad=pad_dur=4",
            *h264, "-c:a", "aac", str(cls.montage)], check=True)
        subprocess.run(ff + [
            "color=black:s=320x180:r=30:d=3.1,drawbox=x=5:y=70:w=48:h=48:color=white:t=fill",
            *h264, str(cls.left)], check=True)
        subprocess.run(ff + ["color=red:s=64x64:r=30:d=1", "-frames:v", "1", *h264, str(cls.tiny)], check=True)
        subprocess.run(ff + [
            "color=black:s=64x64:r=30:d=1,negate=enable='lt(mod(n,10),5)'",
            *h264, str(cls.fast)], check=True)

    def test_motion_audio_and_arc(self):
        report = film_director.analyze(self.montage)
        self.assertEqual(report["attentionType"], "editorial_cues")
        self.assertEqual(report["cutTimes"], [3, 6])
        summary = report["summary"]
        self.assertEqual(summary["cutsPerMinute"], 12)
        self.assertTrue(3 <= summary["peak"] < 6)
        self.assertIn("Пик", summary["arc"])
        parts = report["segments"]
        self.assertEqual(parts[0]["start"], 0)
        self.assertEqual(parts[-1]["end"], 10)
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(parts, parts[1:])))
        self.assertGreater(parts[4]["motion"], parts[0]["motion"] + 20)
        self.assertGreater(parts[4]["attention"], parts[0]["attention"] + 15)
        self.assertGreater(parts[4]["audioDb"], parts[0]["audioDb"] + 30)
        self.assertGreater(parts[4]["energy"], parts[8]["energy"])
        self.assertNotEqual(parts[0]["emotion"], parts[4]["emotion"])
        self.assertTrue(all(0 <= p[key] <= 100 for p in parts for key in ["motion", "energy", "attention"]))
        tips = {t["code"]: t for t in report["recommendations"]}
        self.assertEqual(tips["slow_open"]["end"], 3)
        self.assertEqual(tips["quiet_hold"]["end"], 10)
        self.assertNotIn(str(self.root), json.dumps(report, allow_nan=False))

    def test_delayed_stereo_and_silent_tail(self):
        video = self.root / "offset.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=64x64:r=25:d=5",
                        "-itsoffset", "1.5", "-f", "lavfi", "-i",
                        "anoisesrc=d=1.5:seed=9:r=48000,pan=stereo|c0=c0|c1=-1*c0",
                        "-c:v", "libx264", "-threads", "1", "-c:a", "aac", str(video)], check=True)
        parts = film_director.analyze(video)["segments"]
        self.assertLess(parts[0]["audioDb"], -70)
        self.assertGreater(parts[2]["audioDb"], -30)
        self.assertLess(parts[-1]["audioDb"], -70)

    def test_focus_negative_space_silent_and_short_tail(self):
        report = film_director.analyze(self.left)
        self.assertFalse(report["audio"])
        self.assertEqual(report["cutTimes"], [])
        self.assertEqual(report["duration"], 3.1)
        self.assertEqual(report["segments"][-1]["end"], 3.1)
        for part in report["segments"]:
            self.assertLess(part["focusX"], .2)
            self.assertAlmostEqual(part["focusY"], .5, delta=.06)
            self.assertIn("слева", part["composition"])
            self.assertGreater(part["negativeSpace"], .65)
            self.assertIsNone(part["audioDb"])
        self.assertIn("edge_focus", [t["code"] for t in report["recommendations"]])

    def test_one_frame_and_dense_cuts(self):
        report = film_director.analyze(self.tiny)
        self.assertEqual(len(report["segments"]), 1)
        self.assertAlmostEqual(report["duration"], 1/30, places=5)
        self.assertIsNone(report["segments"][0]["focusX"])
        cuts = film_director.analyze(self.fast)
        self.assertEqual(len(cuts["cutTimes"]), 5)
        self.assertEqual(cuts["segments"][0]["motion"], 0)
        self.assertIn("fast_cuts", [t["code"] for t in cuts["recommendations"]])

    def test_project_placement_only_and_mismatched_runtime(self):
        title = dict(kind="text", text="PRIVATE TEXT " * 3, at=1, duration=.4, track=1)
        project = dict(version=2, clips=[
            dict(kind="video", path="private missing source.mov", at=0, duration=3.1, track=0),
            title, dict(title, track=2)], trackSettings={"2": {"hidden": True}})
        before = copy.deepcopy(project)
        report = film_director.analyze(self.left, project)
        self.assertEqual(project, before)
        self.assertTrue(report["projectMatchesDuration"])
        speed = [r for r in report["recommendations"] if r["code"] == "reading_speed"]
        self.assertEqual(len(speed), 1)
        self.assertEqual(speed[0]["clipNumbers"], [1, 2])
        self.assertNotIn("private", json.dumps(report).lower())
        project["clips"][0]["duration"] = 42
        mismatch = film_director.analyze(self.left, project)
        self.assertFalse(mismatch["projectMatchesDuration"])
        self.assertTrue(all(not t["clipNumbers"] for t in mismatch["recommendations"]))
        with self.assertRaises(ValueError):
            film_director.analyze(self.left, {"version": 2, "clips": [dict(title, at=float("nan"))]})

    def test_cli_writes_new_files_only(self):
        target = self.root / "review.json"
        project = self.root / "edit.json"
        project.write_text(json.dumps(dict(version=2, clips=[
            dict(kind="video", path="missing.mp4", at=0, duration=3.1, track=0)])))
        cmd = [sys.executable, "-B", str(S/"film_director.py"), str(self.left),
               "--project", str(project), "--out", str(target)]
        subprocess.run(cmd, check=True)
        contents = target.read_bytes()
        self.assertTrue(json.loads(contents)["projectMatchesDuration"])
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(target.read_bytes(), contents)
        with self.assertRaises(ValueError):
            film_director.analyze(project)


if __name__ == "__main__":
    unittest.main()
