"""Private channel intake and producer handoff, without a model or network."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import channel_intake as intake
import channel_workspace as workspace


class ChannelIntake(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Тест channel"
        workspace.init(self.root, "Demo")
        self.marketing = self.root / "marketing"
        self.original = self.marketing / "drop" / "Lake dawn.mp4"
        self.episode = workspace.episode(self.root, "dawn")
        self.episode.mkdir()
        self.context = self.episode / "context.json"
        workspace.write(self.context, dict(schema=1, channel="Demo", episode="dawn", topic="Do not mute"))
        self.parser = argparse.ArgumentParser()
        intake.register(self.parser.add_subparsers(required=True))

    def invoke(self, action, *options):
        args = self.parser.parse_args([action, "--home", str(self.root), *map(str, options)])
        return args.handler(args)

    def cut(self, *options):
        return self.invoke("draft", "--episode", "dawn", "--media", self.original, *options)

    def clip(self, audio=False):
        sound = ["-f", "lavfi", "-i", "anullsrc=d=1"] if audio else []
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=s=160x96:r=10:d=1", *sound, "-threads", "1",
                        "-c:v", "libx264", str(self.original)], check=True)

    def test_verified_intervals_feed_the_actual_cutaway_planner(self):
        import auto_edit
        import footage_search
        import talking_head_plan
        self.clip()
        item, = self.invoke("ingest", "--confirm-silent")["added"]
        library = self.marketing / "assets"
        video = Path(item["file"])
        self.assertEqual(auto_edit.selected_moments(library, [video]), ([], set()))
        args = argparse.Namespace(id=item["id"], tag=["alpine"], category="location",
                                  moment=[(.15, .95, "Yellow balloon over ridge")])
        footage_search.annotate(library, args)
        import production
        result, = production.clips(library, "video", "alpine")
        self.assertEqual(result["reviewedMoments"], [{"start": .15, "end": .95, "label": "Yellow balloon over ridge"}])
        shots, marked = auto_edit.selected_moments(library, [video])
        self.assertEqual(marked, {video})
        self.assertEqual((shots[0]["start"], shots[0]["end"]), (.15, .95))
        project = dict(fps=30, clips=[dict(id="main", at=0, duration=12, kind="video",
                                           path=str(self.original), track=0)])
        report = {}
        words = [dict(start=5.1, end=5.55, text="balloon")]
        clip, = talking_head_plan.plan(project, words, shots, report)
        self.assertGreaterEqual(clip["offset"], .15)
        self.assertLessEqual(clip["offset"] + clip["duration"], .950001)
        self.assertAlmostEqual(clip["at"], 5.1)
        self.assertEqual(clip["volume"], 0)
        self.assertTrue(report["cues"][0]["scene"].endswith("-m1"))
        video.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            auto_edit.selected_moments(library, [video])

    def test_ingest_and_explicit_cutaway(self):
        self.clip()
        before = self.original.read_bytes()
        report = self.invoke("ingest", "--confirm-silent")
        self.assertEqual(report["rejected"], [])
        item, = report["added"]
        self.assertEqual(self.original.read_bytes(), before)
        self.assertEqual(self.invoke("ingest", "--confirm-silent")["skipped"][0]["id"], item["id"])
        self.assertEqual(intake.footage.load_record(item["metadata"])["creator"], "Demo")
        words = self.root / "words.json"
        words.write_text("[]")
        second = self.root / "second.mp4"
        second.touch()
        with patch("channel_intake.subprocess.run", return_value=subprocess.CompletedProcess(
                [], 0, stdout=json.dumps(dict(status="awaiting_cut_review", cut="test")))) as run:
            data = self.cut("--use-clip", item["id"], "--media", second, "--words", words, "--words", "-",
                            "--talking-head", "--short-captions", "--hook=--no-opening", "--rapid-opening",
                            "--intimate", "--trim-fillers")
            cmd = run.call_args.args[0]
            self.assertEqual(data["usedClips"], [item["id"]])
            self.assertEqual(data["cut"], "test")
            self.assertEqual(cmd[3:6], ["draft", str(self.original), str(second)])
            self.assertEqual(cmd[cmd.index("--broll")+1], item["file"])
            self.assertEqual(cmd[cmd.index("--cutaway-library")+1], str(self.marketing / "assets"))
            self.assertEqual(cmd[cmd.index("--out")+1], str(self.episode / "draft"))
            self.assertEqual(cmd[cmd.index("--memory-library")+1], str(self.marketing / "feedback"))
            self.assertEqual(cmd[cmd.index("--words"):cmd.index("--words")+4], ["--words", str(words), "--words", "-"])
            for flag in ("--brief=montage", "--hook=--no-opening", "--trim-fillers", "--rapid-opening",
                         "--intimate", "--short-captions", "--talking-head", "--channel=Demo"):
                self.assertIn(flag, cmd)
            self.assertNotIn("--no-opening", cmd)
            Path(item["file"]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                self.cut("--use-clip", item["id"])
            run.assert_called_once()

    def test_recorded_audio_needs_specific_declaration(self):
        self.clip(audio=True)
        self.assertEqual(len(self.invoke("ingest", "--confirm-silent")["rejected"]), 1)
        item, = self.invoke("ingest", "--confirm-original-audio")["added"]
        data = json.loads(Path(item["metadata"]).read_text())
        self.assertEqual(data["sourceAudio"], "creator-original")
        self.assertEqual(data["rights"], "owned")

    def test_no_implicit_confirmation_or_ambiguous_intent(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for args in ([], ["--confirm"], ["--confirm-silent", "--confirm-original-audio"]):
                with self.assertRaises(SystemExit):
                    self.invoke("ingest", *args)
        with patch("channel_intake._run", return_value={}) as run:
            self.invoke("ingest", "--vision", "--confirm-silent")
            self.assertIn("--vision", run.call_args.args)

    def test_wrong_episode_references_and_existing_drafts_rejected_before_render(self):
        self.original.touch()
        reference = self.marketing / "assets/reference-clips/20270101-study-000000000000.mp4"
        reference.touch()
        with patch("channel_intake._run") as run:
            for options in (["--use-clip", reference.stem], ["--use-clip", "../escape"],
                            ["--media", reference], ["--hook", "Title"], ["--short-captions"],
                            ["--words", "-"], ["--rapid-opening"], ["--episode", "../escape"]):
                with self.assertRaises((ValueError, OSError)):
                    self.cut(*options)
            target = self.episode / "draft"
            target.symlink_to(self.root / "absent")
            with self.assertRaises(ValueError):
                self.cut()
            target.unlink()
            target.mkdir()
            with self.assertRaises(ValueError):
                self.cut()
            target.rmdir()
            for field in ("schema", "channel", "episode"):
                data = dict(schema=1, channel="Demo", episode="dawn", topic="lake")
                data[field] = "wrong"
                self.context.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    self.cut()
            self.context.unlink()
            with self.assertRaises((ValueError, OSError)):
                self.cut()
            self.context.symlink_to(self.root / workspace.MARKER)
            with self.assertRaises((ValueError, OSError)):
                self.cut()
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
