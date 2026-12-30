"""Offline talking-head B-roll CLI and project checks with local synthetic footage."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import broll
from project import validate


class TalkingHeadBroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="timed cutaways ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        for name, color, seconds in (("speaker", "blue", 26), ("cutaway", "red", 5)):
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            f"color={color}:s=64x64:r=25:d={seconds}", "-f", "lavfi", "-i",
                            f"anullsrc=r=8000:cl=mono:d={seconds}", "-threads", "1",
                            "-c:v", "mpeg4", "-c:a", "aac", str(cls.root/(name+".mp4"))],
                           check=True)
        os.link(cls.root/"cutaway.mp4", cls.root/"same shot.mp4")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.project = folder/"base.json"
        self.out = folder/"new edit"
        self.words = folder/"words.json"
        self.index = folder/"index.json"
        self.source = self.root/"speaker.mp4"
        self.base = dict(version=2, fps=25, width=64, height=64, clips=[
            dict(id="speaker", kind="video", track=0, at=0, duration=16, offset=2,
                 path="../speaker.mp4", speed=1.5, volume=.8, note="keep"),
            dict(id="subtitle", kind="text", track=2, at=0, duration=16, text="caption")])
        self.project.write_text(json.dumps(self.base))
        self.words.write_text(json.dumps([dict(start=5.52, end=6, text="backpack")]))
        self.shot = dict(id="one", path="../cutaway.mp4", start=0, end=5, at=2.5,
                         labels=["backpack"], evidence="forged", score=123456)
        self.save_index(self.shot)

    def save_index(self, *shots):
        self.index.write_text(json.dumps(dict(version=1, scenes=list(shots))))

    def build(self, **kwargs):
        return broll.build(self.project, self.words, self.index, self.out, talking_head=True, **kwargs)

    def test_cli_maps_whisperx_source_and_preserves_original(self):
        self.words.write_text(json.dumps(dict(word_segments=[
            dict(start=.1, end=.5, word="backpack"),
            dict(start=10.28, end=11, word="backpack")])))
        # A stale semantic cache cannot affect the literal planner.
        (self.index.parent/"clip.json").write_text("invalid")
        proc = subprocess.run([sys.executable, "-B", str(SCRIPTS/"broll.py"), str(self.project),
                               str(self.words), str(self.index), "--source", str(self.source),
                               "--talking-head", "--rapid-opening", "--intimate",
                               "--track", "2", "-o", str(self.out)],
                              cwd=self.root, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((self.out/"matches.json").read_bytes())
        self.assertEqual((report["mode"], report["inserted"]), ("talking-head", 1))
        self.assertTrue(report["rapidOpening"] and report["intimate"])
        self.assertEqual(len(report["cues"]), 1)
        self.assertNotIn("forged", json.dumps(report))
        output = json.loads((self.out/"project.json").read_bytes())
        self.assertEqual(output["clips"][-1], self.base["clips"][-1])
        self.assertEqual(output["clips"][1], dict(self.base["clips"][0], path="../../speaker.mp4"))
        insert = validate(output, self.out)["clips"][0]
        self.assertAlmostEqual(insert["at"], 5.52, delta=.04)
        self.assertEqual((insert["track"], insert["volume"], insert["path"]),
                         (2, 0, str(self.root/"cutaway.mp4")))
        self.assertEqual(json.loads(self.project.read_bytes()), self.base)
        with self.assertRaises(FileExistsError):
            self.build()

    def test_legacy_keyword_results_also_ignore_forged_evidence(self):
        report = broll.build(self.project, self.words, self.index, self.out, mode="keywords")
        self.assertEqual(report["inserted"], 1)
        self.assertNotIn("forged", json.dumps(report))

    def test_hardlinked_footage_is_only_used_once(self):
        self.save_index(self.shot, dict(self.shot, id="two", path="../same shot.mp4", labels=["bicycle"]))
        self.words.write_text(json.dumps([dict(start=5, end=5.4, text="backpack"),
                                          dict(start=11, end=11.4, text="bicycle")]))
        self.assertEqual(self.build()["inserted"], 1)

    def test_invalid_visual_metadata_and_stale_scenes_fail_cleanly(self):
        for edits in (dict(labels="backpack"), dict(labels=[{}]), dict(actions=[False]),
                      dict(ocr=[]), dict(speech=5), dict(description={}), dict(id=19),
                      dict(at=float("nan")), dict(start=5, at=5), dict(end=5.01),
                      dict(path="."), dict(path="../missing.mp4")):
            with self.subTest(edits=edits):
                self.save_index(dict(self.shot, **edits))
                with self.assertRaises((ValueError, OSError)):
                    self.build()
                self.assertFalse(self.out.exists())

    def test_wrong_transcript_clock_or_muted_source(self):
        for end, source in ((16.01, None), (26.01, self.source), (1, self.source)):
            self.words.write_text(json.dumps([dict(start=end-.2, end=end, text="backpack")]))
            with self.assertRaises(ValueError):
                self.build(source=source)
        self.base["trackSettings"] = {"0": {"mute": True}}
        self.project.write_text(json.dumps(self.base))
        self.words.write_text(json.dumps([dict(start=10, end=11, text="backpack")]))
        with self.assertRaisesRegex(ValueError, "audible"):
            self.build(source=self.source)
        self.assertFalse(self.out.exists())

    def test_incompatible_flags_subtitles_and_dangling_output(self):
        for opts in (dict(mode="clip"), dict(seconds=1), dict(gap=0), dict(limit=10), dict(clip_min=.5)):
            with self.assertRaisesRegex(ValueError, "talking-head"):
                self.build(**opts)
        for flag in ("rapid_opening", "intimate"):
            with self.assertRaisesRegex(ValueError, "talking-head"):
                broll.build(self.project, self.words, self.index, self.out, **{flag: True})
        self.words = self.words.with_suffix(".srt")
        self.words.write_text("1\n00:00:05,000 --> 00:00:06,000\nbackpack\n")
        with self.assertRaisesRegex(ValueError, "SRT"):
            self.build()
        self.out.symlink_to("missing", target_is_directory=True)
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertTrue(self.out.is_symlink())
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
