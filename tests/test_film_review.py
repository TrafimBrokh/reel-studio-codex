"""Combined report contracts on small, synthetic exports with no external services."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import film_review


class FilmReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="reel offline review ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.video = cls.root/"private sample.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=240x320:r=30:d=0.8",
                        "-f", "lavfi", "-i", "testsrc2=s=240x320:r=30:d=1.2", "-filter_complex",
                        "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-c:v", "libx264",
                        "-threads", "1", str(cls.video)], check=True)
        cls.project = cls.root/"private cut.json"
        cls.project.write_text(json.dumps(dict(version=2, width=240, height=320, fps=30, clips=[
            dict(id="shot", kind="video", path=cls.video.name, at=0, duration=2, track=0),
            dict(id="title", kind="text", text="Open", at=.2, duration=1, track=1,
                 fontSize=28, x=.5, y=.98)])))

    def test_self_contained_report_with_csv(self):
        csv = self.root/"retention.csv"
        csv.write_text("seconds,retention_percent\n0,100\n0.5,91\n0.9,104\n1.2,80\n1.8,79\n2,72\n")
        out = self.root/"full report"
        summary = json.loads(subprocess.check_output([
            sys.executable, "-B", str(SCRIPTS/"film_review.py"), str(self.video), "--no-faces",
            "--retention", str(csv), "-o", str(out)]))
        result = json.loads((out/"review.json").read_bytes())
        self.assertEqual(summary["warnings"], [])
        self.assertIsNone(result["vision"])
        self.assertIsNone(result["faces"])
        self.assertIsNone(result["repair"])
        self.assertEqual(result["retention"]["summary"]["largestDrop"], 24)
        self.assertTrue(result["retention"]["drops"][0]["segmentIndexes"])
        self.assertEqual(result["director"]["attentionType"], "editorial_cues")
        issue = next(n for n in result["quality"]["issues"] if n["code"] == "black")
        self.assertTrue((out/"quality"/issue["image"]).is_file())
        html = (out/"review.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("<svg "), 2)
        for part in ("Удержание по данным CSV", "00:00.000", "data:image/jpeg;base64,", "104%"):
            self.assertIn(part, html)
        self.assertNotIn("<script", html)
        self.assertNotIn(str(self.root), html)
        self.assertNotIn(self.video.name, html)

    def test_optional_failures_preserve_core(self):
        stages = []
        out = self.root/"partial"
        with patch("film_vision.critique", side_effect=ValueError("private backend details")):
            result = film_review.review(self.video, out, model="offline", faces=False,
                                        csv_text="bad inputs", progress=stages.append)
        self.assertEqual(stages, ["quality", "director", "vision", "retention", "report", "done"])
        self.assertEqual(len(result["warnings"]), 2)
        self.assertIsNone(result["vision"])
        self.assertIsNone(result["retention"])
        html = (out/"review.html").read_text(encoding="utf-8")
        self.assertIn("Проверено не всё", html)
        self.assertNotIn("private backend", html)
        self.assertNotIn("Удержание по данным CSV", html)

    def test_repair_uses_measured_findings_only(self):
        advisory = dict(code="vision_overlap", severity="warning", start=.5, end=1, message="<script>note</script>")
        vision = dict(summary="</section><iframe>", beats=[], issues=[advisory])
        face = dict(code="face_title", start=.5, end=1, severity="warning", message="Лицо")
        out = self.root/"advice"
        with patch("film_vision.critique", return_value=vision), \
                patch("face_review.analyze", return_value=dict(issues=[face])), \
                patch("sys.platform", "darwin"), \
                patch("visual_repair.repair", side_effect=ValueError("repair failed")) as repair:
            result = film_review.review(self.video, out, model="local", project=self.project,
                                        fix=True, locked=[1])
        self.assertIsNone(result["repair"])
        self.assertTrue(result["warnings"])
        self.assertEqual(repair.call_args.kwargs["locked"], [1])
        self.assertEqual(repair.call_args.kwargs["report"]["issues"], result["quality"]["issues"] + [face])
        html = (out/"review.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertNotIn("<iframe>", html)
        self.assertIn("&lt;script&gt;note", html)

    def test_output_must_be_fresh(self):
        with self.assertRaises(FileExistsError):
            film_review.review(self.video, self.root)
        with self.assertRaises(ValueError):
            film_review.review(self.video, self.root/"unused", fix=True)
        self.assertFalse((self.root/"unused").exists())
        self.assertEqual(film_review._thumbnail(self.root, "../private.jpg", [256]), "")
        self.assertEqual(film_review._stamp(59.9998), "01:00.000")

    @unittest.skipUnless(sys.platform == "darwin", "Requires macOS renderer")
    def test_render_repair_recheck(self):
        import timeline
        source = self.project.read_bytes()
        video = timeline.render(json.loads(source), self.root, self.root/"original")
        out = self.root/"checked"
        result = film_review.review(video, out, project=self.project, faces=False, fix=True)
        self.assertFalse(result["warnings"])
        repair = result["repair"]
        self.assertTrue((out/"repair"/repair["video"]).is_file())
        self.assertEqual(repair["changes"][0]["clipId"], "title")
        self.assertFalse(any(i.get("clipId") == "title" for i in repair["after"]["issues"]))
        self.assertEqual(self.project.read_bytes(), source)
        self.assertIn("Повторная проверка", (out/"review.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
