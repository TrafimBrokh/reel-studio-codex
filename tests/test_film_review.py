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

    def test_reject_upload_alias_before_resolving_input(self):
        link = self.root/"alias.mp4"
        link.symlink_to(self.video)
        with patch("gemini_review.review") as upload:
            with self.assertRaisesRegex(ValueError, "original local MP4"):
                film_review.review(link, self.root/"alias report", gemini=True)
            upload.assert_not_called()
        self.assertFalse((self.root/"alias report").exists())

    def test_script_is_opt_in_and_bound_before_local_checks(self):
        spoken = self.root/"spoken.txt"
        spoken.write_text("A private line.\n", encoding="utf-8")
        out = self.root/"spoken review"
        for options in [dict(script=spoken, gemini=True), dict(script=spoken, allow_script=True),
                        dict(gemini=True, allow_script=True), dict(script=spoken, allow_script=1, gemini=True)]:
            with self.assertRaises(ValueError):
                film_review.review(self.video, out, **options)
            self.assertFalse(out.exists())

        def compare(movie, *, allow_upload, script, allow_script):
            self.assertTrue(allow_upload and allow_script)
            self.assertEqual(script.read_text(), "A private line.")
            return dict(model="test", summary="Demo", deleted=True, hasAudio=False, notes=[],
                        coverage=[dict(line=1, start=None, end=None, audio="no_track", evidence="missing",
                                       graphicTiming="late", cognitiveLoad="overloaded", heard="",
                                       visuals="<img>", discrepancy="Late", suggestion="Shorten")])

        def changed(stage):
            if stage == "gemini":
                spoken.write_text("Edited after approval")

        with patch("gemini_review.review", side_effect=compare) as send:
            result = film_review.review(self.video, out, script=spoken, allow_script=True,
                                        gemini=True, faces=False, progress=changed)
        send.assert_called_once()
        self.assertFalse(send.call_args.kwargs["script"].exists())
        self.assertEqual(result["warnings"], [])
        html = (out/"review.html").read_text()
        self.assertIn("Реплика 1 · Нет аудио", html)
        self.assertIn("перегруженный кадр", html)
        self.assertIn("&lt;img&gt;", html)
        self.assertNotIn("A private line", html)
        self.assertNotIn("start", next(film_review.review_script.line_notes(result["gemini"])))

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

    def test_full_movie_is_an_explicit_separate_pass(self):
        verdict = dict(model="example", hasAudio=True, deleted=True, summary="<script>raw</script>",
                       notes=[dict(start=.15, end=.5, priority="high", category="sync",
                                   issue="Timing", suggestion="<b>check</b>")])
        stages = []
        with patch("gemini_review.review", return_value=verdict) as send:
            for bad in ["yes", 1, None]:
                with self.assertRaises(ValueError):
                    film_review.review(self.video, self.root/"no upload", gemini=bad)
            local = film_review.review(self.video, self.root/"default", faces=False)
            send.assert_not_called()
            self.assertIsNone(local["gemini"])
            out = self.root/"remote"
            with patch("visual_repair.repair", side_effect=ValueError("test")) as repair:
                result = film_review.review(self.video, out, project=self.project, gemini=True,
                                            fix=True, faces=False, progress=stages.append)
            send.assert_called_once_with(self.video.resolve(), allow_upload=True)
            self.assertEqual(repair.call_args.kwargs["report"]["issues"], result["quality"]["issues"])
            self.assertIn("gemini", stages)
            self.assertIsNone(result["frames"])
            html = (out/"review.html").read_text()
            self.assertIn("00:00.150", html)
            self.assertIn("со звуком", html)
            self.assertIn("&lt;b&gt;check", html)
            self.assertNotIn("<script>", html)

    def test_missing_google_service_keeps_local_guide(self):
        with patch("gemini_review.review", side_effect=ValueError("private response")) as send:
            out = self.root/"fallback"
            report = film_review.review(self.video, out, faces=False, gemini=True)
        self.assertEqual(send.call_count, 1)
        self.assertIsNone(report["gemini"])
        self.assertTrue(report["frames"]["frames"])
        self.assertTrue((out/"frames"/"review.md").is_file())
        html = (out/"review.html").read_text()
        self.assertIn("Gemini", html)
        self.assertIn('class="sheet"', html)
        self.assertNotIn("private response", html)
        self.assertNotIn("Разбор всего ролика · Gemini", html)

    def test_cleanup_warning_is_visible(self):
        verdict = dict(model="demo", hasAudio=False, deleted=False, summary="No audio", notes=[])
        with patch("gemini_review.review", return_value=verdict):
            out = self.root/"unconfirmed"
            result = film_review.review(self.video, out, faces=False, gemini=True)
            self.assertIn("удаление", result["warnings"][0])
            self.assertIn("без звуковой дорожки", (out/"review.html").read_text())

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
