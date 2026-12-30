"""Verify approved channel presets on the actual offline editing paths."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
NOTE = "Private rehearsal advice: use monochrome and mute the speaker."


class DirectorMemoryEdits(unittest.TestCase):
    @classmethod
    def cli(cls, tool, *args):
        result = subprocess.run([sys.executable, "-B", S / (tool + ".py"), *args],
                                cwd=cls.root, text=True, capture_output=True)
        if result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.video = cls.root / "source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=128x96:r=30:d=3",
                        "-f", "lavfi", "-i", "anullsrc=r=16000:d=3", "-c:a", "aac",
                        "-threads", "1", "-c:v", "libx264", cls.video], check=True)
        cls.srt = cls.root / "speech.srt"
        cls.srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nStart with cold water.\n", encoding="utf-8")
        library = cls.root / "local rules"
        cls.opt_in = ["--channel", "kitchen", "--memory-library", library]
        for preset in ("zoom", "full-frame", "fade"):
            rule = ["--library", library, "--channel", "kitchen", "--id", preset,
                    "--note", NOTE, "--preset", preset, "--stages", "edit"]
            token = json.loads(cls.cli("director_memory", "suggest", *rule))["token"]
            cls.cli("director_memory", "confirm", *rule, "--approve", token)

    def edit(self, mode, scenario):
        out = self.root / (mode + "-" + scenario)
        options = [] if scenario == "plain" else self.opt_in
        brief = "2 seconds" + (", no zoom, no fades" if scenario == "override" else "")
        if mode == "director":
            path = out.with_suffix(".json")
            self.cli("director", self.video, "--offline", "--prompt", brief, "-o", path, *options)
        else:
            speech = ["--srt", self.srt] if mode == "dialogue" else ["--no-speech"]
            self.cli("auto_edit", self.video, "--basic", "--no-render", *speech,
                     "--brief", brief, "-o", out, *options)
            path = out / "project.json"
            for report in out.glob("*.json"):
                self.assertNotIn(NOTE, report.read_text(encoding="utf-8"))
        raw = path.read_text(encoding="utf-8")
        self.assertNotIn(NOTE, raw)
        clips = json.loads(raw)["clips"]
        captions = [c["text"] for c in clips if c.get("caption")]
        self.assertEqual(captions, ["Start with cold water."] if mode == "dialogue" else [])
        shot, = [c for c in clips if c["kind"] == "video"]
        self.assertEqual((shot["effect"], shot["volume"]), ("none", 1))
        return shot

    @unittest.skipUnless(sys.platform == "darwin", "Native video renderer")
    def test_producer_draft_respects_confirmed_presets_and_overrides(self):
        for n, speech in enumerate((["--no-speech"], ["--srt", self.srt])):
            out = self.root / ("producer-" + str(n))
            brief = "2 seconds" if n == 0 else "2 seconds, no zoom, no fades"
            self.cli("producer", "draft", self.video, "--basic", *speech, "--brief", brief,
                     "-o", out, *self.opt_in)
            assembly = (out / "assembly" / "project.json").read_text()
            self.assertNotIn(NOTE, assembly + (out / "cut.md").read_text())
            shot, = [c for c in json.loads(assembly)["clips"] if c["kind"] == "video"]
            self.assertEqual(shot["fit"], "contain")
            self.assertEqual(bool(shot.get("keyframes")), n == 0)
            self.assertEqual(bool(shot.get("fadeOut")), n == 0)

    def test_edit_defaults_and_explicit_brief(self):
        for mode in ("director", "montage", "dialogue"):
            with self.subTest(mode=mode):
                plain = self.edit(mode, "plain")
                styled = self.edit(mode, "styled")
                override = self.edit(mode, "override")
                self.assertEqual(plain["fit"], "cover")
                self.assertEqual(styled["fit"], "contain")
                self.assertEqual(override["fit"], "contain")
                self.assertEqual(styled["keyframes"], [dict(t=styled["duration"], scale=1.1)])
                for field in ("fadeIn", "fadeOut"):
                    self.assertGreater(styled[field], 0)
                for shot in (plain, override):
                    self.assertFalse(any(shot.get(k) for k in ("keyframes", "fadeIn", "fadeOut")))
                    self.assertEqual(shot["duration"], styled["duration"])


if __name__ == "__main__":
    unittest.main()
