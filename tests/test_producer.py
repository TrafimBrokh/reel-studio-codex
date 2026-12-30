"""Editorial checkpoint contracts, without a network or speech model."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import producer


class StoryCut(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.video = self.root/"lake.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=240x320:r=30:d=1",
                        "-c:v", "libx264", "-threads", "1", str(self.video)], check=True)
        self.project = self.root/"project.json"
        self.data = dict(version=2, width=240, height=320, fps=30, clips=[
            dict(id="main", track=1, kind="video", at=0, duration=1, path="lake.mp4"),
            dict(id="insert", track=2, kind="video", at=.2, duration=.4, path="lake.mp4", volume=0),
            dict(id="title", track=3, kind="text", at=0, duration=.6, text="Hello", fontSize=20)])
        self.project.write_text(json.dumps(self.data))
        self.work = self.root/"story"

    @staticmethod
    def _render(project, root, folder):
        folder.mkdir()
        (folder/"export.mp4").write_bytes(b"fixture")
        return folder/"export.mp4"

    def draft(self):
        return producer.cli(["draft", "--project", str(self.project), "--out", str(self.work)])

    def finish(self, result, *opts):
        return producer.cli(["finish", str(self.work), "--approved-cut", result["cut"],
                             "--out", str(self.root/"delivery"), *opts])

    def test_story_isolated_and_layers_preserved(self):
        original = self.project.read_bytes()
        with patch("timeline.render", side_effect=self._render) as render:
            result = self.draft()
            self.assertEqual(result["status"], "awaiting_cut_review")
            self.assertEqual([x["id"] for x in render.call_args.args[0]["clips"]], ["main"])
            self.assertIn("lake.mp4", Path(result["sheet"]).read_text())
            self.data["clips"][2]["text"] = "New"
            decorated = self.root/"polish.json"
            decorated.write_text(json.dumps(self.data))
            with patch("producer._review_export", return_value={}):
                final = self.finish(result, "--project", str(decorated))
            self.assertEqual(json.loads(Path(final["project"]).read_text())["clips"][-1]["text"], "New")
            self.assertEqual(self.project.read_bytes(), original)
            with self.assertRaises(FileExistsError):
                self.draft()

    def test_stale_cut_or_different_sources_stop_the_render(self):
        with patch("timeline.render", side_effect=self._render) as render:
            result = self.draft()
            with self.assertRaises(ValueError):
                self.finish({"cut":"wrong"})
            self.data["clips"][0]["duration"] = .9
            self.project.write_text(json.dumps(self.data))
            with self.assertRaisesRegex(ValueError, "changed"):
                self.finish(result, "--project", str(self.project))
            self.video.write_bytes(self.video.read_bytes()+b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                self.finish(result)
            Path(result["preview"]).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "exact draft"):
                self.finish(result)
            render.assert_called_once()
            self.assertFalse((self.root/"delivery").exists())

    def test_comparison_rejects_another_cut_before_render_or_upload(self):
        with patch("timeline.render", side_effect=self._render) as render:
            result = self.draft()
            (self.root/"delivery.json").write_text(json.dumps(dict(schema=1, cut="wrong")))
            with self.assertRaisesRegex(ValueError, "same reviewed"):
                self.finish(result, "--compare", str(self.root), "--gemini-upload")
            render.assert_called_once()

    def test_local_default_and_scoped_review(self):
        report = dict(quality=dict(duration=1, issues=[], summary=dict(errors=0, warnings=1)),
                      faces=None, director=dict(recommendations=[]), frames=dict(hasAudio=False),
                      warnings=[], gemini=None, repair=None)
        with patch("timeline.render", side_effect=self._render), patch("film_review.review", return_value=report) as check:
            result = self.draft()
            old = self.finish(result)
            self.assertFalse(check.call_args.kwargs["gemini"])
            self.assertTrue(check.call_args.kwargs["frames"])
            self.assertIn("дорожка отсутствует", Path(old["review"]).read_text())
            report["gemini"] = dict(summary="[no](https://example.test/)", notes=[
                dict(start=.1, end=.5, issue="Small", suggestion="Enlarge")])
            report["quality"]["summary"]["warnings"] = 0
            new = producer.cli(["finish", str(self.work), "--approved-cut", result["cut"], "--gemini-upload",
                                "--fix", "--lock-track", "2", "--no-faces", "--compare", str(self.root/"delivery"),
                                "-o", str(self.root/"v2")])
            self.assertTrue(check.call_args.kwargs["gemini"])
            self.assertFalse(check.call_args.kwargs["faces"])
            self.assertTrue(check.call_args.kwargs["fix"])
            self.assertEqual(check.call_args.kwargs["locked"], [2])
            notes = Path(new["review"]).read_text()
            self.assertIn("1 → 0", notes)
            self.assertIn("00:00.100–00:00.500", notes)
            self.assertNotIn("[no](", notes)
            self.assertIn("Small → Enlarge", notes)

    def test_draft_and_delivery_in_linked_folder(self):
        actual = self.root/"nested"/"renders"
        actual.mkdir(parents=True)
        alias = self.root/"alias"
        alias.symlink_to(actual, target_is_directory=True)
        self.work = alias/"draft"
        with patch("timeline.render", side_effect=self._render), patch("producer._review_export", return_value={}):
            result = self.draft()
            final = producer.cli(["finish", str(self.work), "--approved-cut", result["cut"],
                                  "--out", str(alias/"movie")])
            for file in (Path(result["assembly"]), Path(final["project"])):
                relative = json.loads(file.read_text())["clips"][0]["path"]
                self.assertEqual((file.parent / relative).resolve(strict=True), self.video)

    def test_from_recordings(self):
        with patch("timeline.render", side_effect=self._render):
            result = producer.cli(["draft", str(self.video), "--no-speech", "--size", "240x320",
                                   "--brief", 'one shot, title "Lake"', "-o", str(self.work)])
        self.assertTrue(Path(result["assembly"]).exists())
        self.assertTrue((self.work/"assembly"/"brief.json").exists())
        self.assertEqual(result["track"], 0)

    def test_memory_only_applies_to_recordings(self):
        for opts in (["--channel", "example"], ["--memory-library", "unexpected"]):
            with self.assertRaises(ValueError):
                producer.cli(["draft", "--project", str(self.project), "-o", str(self.work), *opts])
            self.assertFalse(self.work.exists())

    def test_audio_lanes_and_solo(self):
        narration = dict(id="words", track=4, kind="audio", role="voice")
        bed = dict(id="bed", track=5, kind="audio")
        self.data["clips"].extend([narration, bed])
        self.assertEqual([c["id"] for c in producer._base(self.data, 1, False)[0]["clips"]], ["main", "words"])
        self.assertIn(bed, producer._base(self.data, 1, True)[0]["clips"])
        self.data["trackSettings"] = {"5": {"solo": True}}
        with self.assertRaises(ValueError):
            producer._base(self.data, 1, False)

    def test_generated_dialogue_reserves_graphics_lane(self):
        from captions import write_srt
        voice = self.root/"dialogue.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.video), "-f", "lavfi", "-i",
                        "anullsrc=r=16000:d=1", "-c:v", "copy", "-c:a", "aac", str(voice)], check=True)
        source = self.root/"voice.srt"
        write_srt([(0, 27, "The lake at dawn.")], source, 30)
        with patch("timeline.render", side_effect=self._render):
            result = producer.cli(["draft", str(voice), "--srt", str(source), "--basic",
                                   "--brief", 'one shot, title "Lake"', "-o", str(self.work)])
        layers = json.loads(Path(result["assembly"]).read_bytes())["clips"]
        self.assertEqual({c["track"] for c in layers if c.get("caption")}, {4})
        self.assertNotIn(3, {c["track"] for c in layers})

    def test_conflicting_inputs(self):
        with self.assertRaises(ValueError):
            producer.cli(["draft", str(self.video), "--project", str(self.project), "-o", str(self.work)])
        self.assertFalse(self.work.exists())

    @unittest.skipUnless(sys.platform == "darwin", "Requires macOS renderer")
    def test_real_render(self):
        result = self.draft()
        clean = json.loads((self.work/"cut"/"project.json").read_text())
        self.assertEqual(len(clean["clips"]), 1)
        final = self.finish(result)
        self.assertEqual(final["status"], "needs_review")
        self.assertTrue(Path(final["review"]).is_file())
        self.assertTrue(Path(final["report"]).is_file())
        self.assertTrue((self.root/"delivery/review/frames/contact-sheet.jpg").is_file())
        self.assertEqual(final["checks"]["openingSamples"], 4)
        self.assertEqual(final["checks"]["comparedLines"], 0)
        self.assertFalse(final["checks"]["geminiReviewed"])
        self.assertTrue(Path(final["build"]).is_file())
        self.assertTrue(Path(final["video"]).is_file())
        self.assertEqual(len(json.loads(Path(final["project"]).read_text())["clips"]), 3)


if __name__ == "__main__":
    unittest.main()
