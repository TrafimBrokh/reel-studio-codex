"""Public CLI boundaries for the six editing-quality tools."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import auto_edit
import gemini_format
import music_library
import producer
import production


class QualityHandoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.draft = self.root / "draft"

    def test_numeric_caption_labels_drop_only_sentence_punctuation(self):
        from line_motion_compare import layers
        from line_motion_progress import layers as graph
        colors = dict(ink="#FFFFFF", accent="#FEDE01", muted="#663388")
        beats = [dict(text="45 минут,", cue=0), dict(text="18 минут.", cue=1)]
        rows = layers(beats, [45, 18], colors)
        self.assertEqual([r["text"] for r in rows if r["kind"] == "text"], ["45 минут", "18 минут"])
        self.assertEqual(beats[0]["text"], "45 минут,")
        rows = graph([dict(text="2,5%,", cue=0), dict(text="6%.", cue=1)], [2.5, 6], colors, folder=self.root)
        self.assertEqual([r["text"] for r in rows if r["kind"] == "text"], ["2,5%", "6%"])

    def test_constraints_leave_no_draft(self):
        for flags in (["--project", "edited.json", "--delivery", "auto"],
                      ["--project", "edited.json", "--adaptive-opening"],
                      ["a.mp4", "--brief", "vertical", "--adaptive-opening"],
                      ["a.mp4", "--brief", "vertical", "--no-speech", "--delivery", "calm"]):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                producer.cli(["draft", *flags, "--out", str(self.draft)])
            self.assertFalse(self.draft.exists())

    def test_retry_and_review_of_a_silent_film(self):
        video = self.root / "source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x240:r=25:d=1",
                        "-threads", "1", "-c:v", "libx264", str(video)], check=True)
        base = ["draft", str(video), "--basic", "--brief", "vertical", "--size", "160x240", "-o", str(self.draft)]
        with self.assertRaises(ValueError):
            producer.cli([*base, "--talking-head", "--adaptive-opening"])
        self.assertFalse(self.draft.exists())
        pending = producer.cli([*base, "--no-speech"])
        dest = self.root / "out"
        with patch("gemini_review.review", side_effect=AssertionError("unexpected upload")):
            result = producer.cli(["finish", str(self.draft), "--approved-cut", pending["cut"],
                                   "--review-format", "tutorial", "--no-opening", "--no-faces", "-o", str(dest)])
        self.assertEqual(result["checks"]["reviewProfile"], gemini_format.checklist("tutorial"))
        self.assertFalse(result["checks"]["geminiReviewed"])
        review = (dest / "review.md").read_text()
        self.assertNotIn("Слышны целые фразы", review)
        self.assertNotIn("Сверьте изображение и звук", review)
        self.assertIn("tutorial", review)
        with self.assertRaises(FileExistsError):
            producer.cli([*base, "--no-speech"])

    def test_music_preferences_reach_episode(self):
        home = self.root / "studio"
        production.cli(["init", "--home", str(home), "--channel", "Nature"])
        opts = ["start", "--home", str(home), "--episode", "one", "--topic", "field", "--mood", "спокойный",
                "--energy", "0.2"]
        with self.assertRaisesRegex(ValueError, "Index"):
            production.cli(opts)
        with wave.open(str(self.root / "quiet.wav"), "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", ""))
            audio.writeframes(bytes(16000 * 2 * 4))
        manifest = self.root / "approved.json"
        manifest.write_text(json.dumps([dict(licensed=True, title="field", path="quiet.wav",
                                             moods=["calm"], tags=["field"], energy=0.2)]))
        music_library.index(manifest, home / "marketing/assets/music/index", analyze=True)
        out = production.cli(opts)
        data = json.loads(Path(out["context"]).read_text())
        self.assertEqual(data["musicRequest"], dict(moods=["спокойный"], energy=.2))
        self.assertEqual(data["tracks"][0]["title"], "field")
        self.assertEqual(data["tracks"][0]["energy"], .2)

    def test_delivery_preserves_question_without_replaying_bad_take(self):
        source = self.root / "demo.mp4"
        def select(groups, *args):
            return dict(clips=[
                dict(kind="video", id="first", offset=0, at=0),
                dict(kind="text", at=0, duration=1, text="Why now?"),
                dict(kind="video", id="reply", offset=4, at=1),
                dict(kind="text", at=1, duration=2, text="The date changed.")],
                takeReview=[
                    dict(id="first", candidates=[
                        dict(selected=True, start=0, end=1, text="Why now?"),
                        dict(selected=False, start=2, end=3.5, text="Why now?")],
                        delivery=dict(status="ranked", reason="test")),
                    dict(id="reply", candidates=[
                        dict(selected=True, start=4, end=6, text="The date changed.")])])
        def cut(exclude):
            report = dict(cuts=[], retakes=[], warnings=[])
            fields = dict(exclude=exclude, topic="")
            with patch("takes.assemble", select), patch("auto_edit.media_info", return_value=dict(duration=6)):
                auto_edit.dialogue({source: self.root / "subtitles.srt"}, {}, fields, self.root,
                                   report, delivery="expressive")
            return [(row["offset"], row["duration"]) for row in report["cuts"]]
        self.assertEqual(cut([]), [(0, 1), (4, 2)])
        self.assertEqual(cut(["why"]), [(4, 2)])
