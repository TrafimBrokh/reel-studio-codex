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

    def test_from_recordings(self):
        with patch("timeline.render", side_effect=self._render):
            result = producer.cli(["draft", str(self.video), "--no-speech", "--size", "240x320",
                                   "--brief", 'one shot, title "Lake"', "-o", str(self.work)])
        self.assertTrue(Path(result["assembly"]).exists())
        self.assertTrue((self.work/"assembly"/"brief.json").exists())
        self.assertEqual(result["track"], 0)

    def test_audio_lanes_and_solo(self):
        narration = dict(id="words", track=4, kind="audio", role="voice")
        bed = dict(id="bed", track=5, kind="audio")
        self.data["clips"].extend([narration, bed])
        self.assertEqual([c["id"] for c in producer._base(self.data, 1, False)[0]["clips"]], ["main", "words"])
        self.assertIn(bed, producer._base(self.data, 1, True)[0]["clips"])
        self.data["trackSettings"] = {"5": {"solo": True}}
        with self.assertRaises(ValueError):
            producer._base(self.data, 1, False)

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
        self.assertTrue(Path(final["build"]).is_file())
        self.assertTrue(Path(final["video"]).is_file())
        self.assertEqual(len(json.loads(Path(final["project"]).read_text())["clips"]), 3)


if __name__ == "__main__":
    unittest.main()
