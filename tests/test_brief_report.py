"""Offline director audits and an opt-in Pexels import against fixture responses."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import brief_report
import project
import stock


class BriefReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="brief audit ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.clip = cls.root/"secret footage.mp4"
        cls.silent = cls.root/"output file.mp4"
        inputs = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:r=25:d=2"]
        subprocess.run(inputs + ["-f", "lavfi", "-i", "anullsrc", "-t", "2", "-c:v", "libx264",
                                 "-c:a", "aac", str(cls.clip)], check=True)
        subprocess.run(inputs + ["-t", "1", "-c:v", "libx264", str(cls.silent)], check=True)
        cls.path = cls.root/"source project.json"
        cls.path.write_text(json.dumps(dict(version=2, width=64, height=64, fps=25, custom="keep",
                                            trackSettings={"0": {"mute": True}},
                                            clips=[dict(id="private id", track=0, kind="video", at=0,
                                                        path=cls.clip.name, duration=1),
                                                   dict(id="title", track=1, kind="text", at=0, duration=.4,
                                                        text="https://private.invalid/a")])))

    def test_explicit_portrait_requirement(self):
        for brief in ("Вертикальный ролик на 1 секунду", "Vertical video for 1 second", "portrait"):
            request, unknown = brief_report._requirements(brief, 1, None, None)
            self.assertEqual(request["aspect"], "9:16")
            self.assertFalse(unknown)
            self.assertIn("aspect", brief_report.build_report(brief, self.path)["unmet"])
        self.assertTrue(brief_report._requirements("Vertical video 16:9", 1, None, None)[1])
        self.assertTrue(brief_report._requirements("portrait with a red bicycle", 1, None, None)[1])

    def test_cli_measures_export(self):
        result = json.loads(subprocess.check_output([
            sys.executable, "-B", str(SCRIPTS/"brief_report.py"), str(self.path),
            "--brief", '1s, 25 fps, 1:1, no sound, no captions, title "https://private.invalid/a"',
            "--size", "64x64", "--format", "mp4", "--export", str(self.silent)]))
        self.assertEqual(result["status"], "met")
        self.assertEqual(result["export"]["seconds"], 1)
        self.assertFalse(result["export"]["audio"])
        for secret in ("secret footage", str(self.root), "https", "private id"):
            self.assertNotIn(secret, json.dumps(result))

    def test_director_brief_limit(self):
        # A directive near the end of an accepted request must survive the audit.
        brief = "x" * 7996 + ", 2s"
        report = brief_report.build_report(brief, self.path)
        self.assertIn("seconds", report["unmet"])
        self.assertEqual(report["unknown"], ["manualReview"])
        with self.assertRaises(ValueError):
            brief_report.build_report(brief + ".", self.path)

    def test_export_disagrees(self):
        report = brief_report.build_report("1s, 25fps", self.path, self.clip, format="webm")
        self.assertEqual(set(report["unmet"]), {"export.seconds", "export.audio", "format"})
        self.assertIn("export", brief_report.build_report("1s", self.path, self.root/"absent.mp4")["unmet"])

    def test_local_gaps_and_unknowns(self):
        prompt = '2 секунды, заголовок «Привет», без музыки, улыбка героя'
        with patch.object(stock, "_open") as network:
            report = brief_report.build_report(prompt, self.path)
            self.assertCountEqual(report["unmet"], ["seconds", "title"])
            self.assertEqual(report["unknown"], ["manualReview"])
            self.assertEqual(report["visualGaps"], [{"at": 1, "duration": 1}])
            start, end = next(row["expected"][0] for row in report["checks"] if row["field"] == "manualReview")
            self.assertEqual(prompt[start:end], "улыбка героя")
            for args in (dict(query="test"), dict(query="test", allow_pexels=True)):
                with self.assertRaises(ValueError):
                    brief_report.stock_for_gap("1s", self.path, **args)
            with self.assertRaises(ValueError):
                brief_report.stock_for_gap("2s", self.path, video_id=7, copy=self.root/"no")
            network.assert_not_called()

    def test_api_dict_captions_order_and_audio(self):
        edit = project.validate(json.loads(self.path.read_bytes()), self.root)
        edit["clips"][1]["caption"] = True
        edit["trackSettings"]["1"] = {"hidden": True}
        edit["clips"][0]["keyframes"] = [{"t": 1, "volume": 1}]
        brief = "order 2,1, subtitles, source 50%"
        report = brief_report.build_report(brief, edit, media=[self.silent, self.clip])
        self.assertCountEqual(report["unmet"], ["order", "subtitles", "sourceVolume"])
        self.assertEqual(report["timeline"]["activeAudio"], 0)
        self.assertIn("order", brief_report.build_report("order 1", edit)["unknown"])
        edit["clips"][0]["path"] = str(self.root/"missing.mp4")
        self.assertEqual(brief_report.build_report("1s", edit)["unmet"], ["assets"])

    @patch.dict(os.environ, PEXELS_API_KEY="fixtureOnly")
    def test_search_and_gap_fill(self):
        video = dict(id=19, url="https://www.pexels.com/video/example-19/", width=64, height=64,
                     duration=2, user=dict(name="Sample", url="https://www.pexels.com/@sample"),
                     video_files=[dict(id=123, file_type="video/mp4", width=64, height=64,
                                       link="https://videos.pexels.com/fixture.mp4")])
        query = io.BytesIO(json.dumps(dict(videos=[video])).encode())
        data = io.BytesIO(self.clip.read_bytes())
        data.headers = {}
        original = self.path.read_bytes()
        dest = self.root/"stock edit"
        with patch.object(stock, "_open", side_effect=[query, io.BytesIO(json.dumps(video).encode()), data]) as op:
            result = brief_report.stock_for_gap("4s, keep private", self.path, allow_pexels=True, query="red")
            self.assertEqual(result["stockSearch"]["results"][0]["creator"], "Sample")
            op.assert_called_once_with(stock.API+"search?query=red&per_page=6&orientation=square", "fixtureOnly")
            report = brief_report.stock_for_gap("4s", self.path, allow_pexels=True, video_id=19, copy=dest)
            with self.assertRaises(FileExistsError):
                brief_report.stock_for_gap("4s", self.path, allow_pexels=True, video_id=19, copy=dest)
            self.assertEqual(op.call_count, 3)
        self.assertEqual(original, self.path.read_bytes())
        self.assertEqual(report["stockAdded"]["at"], 1)
        self.assertEqual(report["visualGaps"], [dict(at=3, duration=1)])
        self.assertEqual(report["unmet"], ["seconds"])
        self.assertEqual(json.loads((dest/"report.json").read_bytes()), report)
        self.assertTrue((dest/"stock/credit.json").is_file())
        raw = json.loads((dest/"project.json").read_bytes())
        self.assertEqual(raw["custom"], "keep")
        self.assertEqual(raw["clips"][0]["path"], "stock/clip.mp4")
        new = project.validate(raw, dest)
        self.assertEqual(new["clips"][0]["volume"], 0)
        self.assertFalse(project.media_info(Path(new["clips"][0]["path"]))["audio"])


if __name__ == "__main__":
    unittest.main()
