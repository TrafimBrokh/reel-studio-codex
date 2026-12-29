"""Frame grids, legacy cut import and real A/V export across supported rates."""
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import read_srt, timecode
from project import FRAME_RATES, validate
from timeline import render


class FrameRates(unittest.TestCase):
    def test_adjacent_boundaries_and_supported_rates(self):
        title = dict(kind="text", track=1, text="A", duration=.1, keyframes=[{"t": .1, "x": .75}])
        project = dict(version=2, clips=[dict(title, id=str(i), at=i*.1) for i in range(10)])
        self.assertEqual(validate(project, ".")["fps"], 30)
        for fps in FRAME_RATES:
            clips = validate(project, ".", fps=fps)["clips"]
            for a, b in zip(clips, clips[1:]):
                self.assertAlmostEqual(a["at"] + a["duration"], b["at"])
                self.assertLessEqual(a["keyframes"][0]["t"], a["duration"])
            self.assertAlmostEqual(sum(c["duration"] for c in clips), 1)
        for fps in ("25", 0, True, 23.976, 120):
            with self.assertRaises(ValueError):
                validate(dict(project, fps=fps), ".")
        self.assertEqual(timecode(1), "00:00:00,033")

    def test_import_legacy_30fps_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=black:s=64x64:r=30:d=1", "-c:v", "libx264",
                            str(root/"test input.mp4")], check=True)
            (root/"plan.json").write_text(json.dumps({"source": "test input.mp4",
                                                       "keep": [[0, .3], [.5, 1]]}))
            (root/"raw.srt").write_text("1\n00:00:00,500 --> 00:00:01,000\nTest\n")
            subprocess.run([sys.executable, "-B", str(S/"project.py"), "--plan", "plan.json",
                            "--captions", "raw.srt", "--fps", "25", "-o", "edit.json"],
                           cwd=root, check=True, stdout=subprocess.DEVNULL)
            data = json.loads((root/"edit.json").read_text())
            self.assertEqual(data["fps"], 25)
            first, second, caption = data["clips"]
            self.assertEqual(second["offset"], .5)
            self.assertEqual(first["duration"], 8/25)
            self.assertEqual(second["at"], first["duration"])
            self.assertEqual(second["at"], caption["at"])
            self.assertEqual(caption["duration"], 12/25)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_export_frame_counts_audio_and_srt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=96x96:r=24:d=1", "-f", "lavfi", "-i",
                            "sine=r=48000:d=1", "-c:v", "libx264", "-c:a", "aac",
                            str(root/"clip.mp4")], check=True)
            for fps, fmt in [(24, "mp4"), (25, "webm"), (50, "mp4"), (60, "mp4")]:
                with self.subTest(fps=fps):
                    base = dict(kind="video", id="base", track=0, path="clip.mp4", at=0, duration=1)
                    text = dict(kind="text", id="caption", track=1, text="Test", fontSize=15,
                                at=1/fps, duration=5/fps, caption=True)
                    project = dict(version=2, width=96, height=96, clips=[base, text])
                    output = root/str(fps)
                    video = render(project, root, output, fmt=fmt, fps=fps)
                    streams = json.loads(subprocess.check_output([
                        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json",
                        str(video)]))["streams"]
                    self.assertEqual(int(streams[0]["nb_read_frames"]), fps)
                    self.assertEqual(Fraction(streams[0]["avg_frame_rate"]), fps)
                    self.assertEqual(streams[1]["sample_rate"], "48000")
                    sound = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(video),
                                                     "-vn", "-f", "s16le", "-ac", "1", "pipe:1"])
                    self.assertAlmostEqual(len(sound)//2, 48000, delta=1024)
                    self.assertEqual(list(read_srt(output/"captions.srt", fps)), [(1, 6, "Test")])
                    self.assertIn(f"{fps} fps", (output/"build.md").read_text())
                    self.assertEqual(json.loads((output/"project.json").read_text())["fps"], fps)
                    self.assertNotIn("fps", project)
