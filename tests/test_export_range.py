"""Selection boundaries and a real composite with nonzero in and out points."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import read_srt
from project import validate
from timeline import export_options, export_window, outputs, render


class ExportRange(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        caption = dict(kind="text", track=1, caption=True, fontSize=15)
        self.source = dict(
            version=2, fps=25, width=128, height=96, clips=[
                dict(caption, id="before", at=0, duration=.2, text="Before"),
                dict(caption, id="a", at=.12, duration=.36, text="First",
                     keyframes=[dict(t=.28, x=.7)], fadeIn=.2),
                dict(caption, id="b", at=.48, duration=.52, text="Second"),
            ], markers=[dict(at=.2, label="In"), dict(at=.8, label="Out")])

    def test_bounds_and_validation(self):
        data = validate(self.source, self.root)
        self.assertEqual(export_window(data, .02), (1, 25))
        self.assertEqual(export_window(data, end=.2), (0, 5))
        for start, end in [(-.01, .5), (1, 1), (.5, .2), (.4, .41), (.1, 1.1),
                           (True, 1), ("0", 1), (float("nan"), 1), (0, float("inf"))]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                export_window(data, start, end)
        for options in [None, [], {"output": "."}, {"fps": True}, {"size": "64x65"}, {"duck": 1}]:
            with self.assertRaises(ValueError):
                export_options(options)

    def test_local_sidecars_and_full_project(self):
        data = validate(self.source, self.root)
        outputs(data, self.root, self.root, False, (5, 20))
        self.assertEqual(list(read_srt(self.root/"captions.srt", 25)),
                         [(0, 7, "First"), (7, 15, "Second")])
        log = (self.root/"build.md").read_text()
        self.assertIn("00:00:00,000 · In", log)
        self.assertNotIn("Out", log)
        self.assertNotIn("before", log)
        self.assertEqual(json.loads((self.root/"project.json").read_text()), data)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_actual_frame_and_audio_cut(self):
        # The sound begins at .4 s in the project, .2 s into the selected export.
        path = self.root/"short test.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=r=48000:d=0.6",
                        str(path)], check=True)
        self.source["clips"].append(dict(id="tone", kind="audio", track=0, at=.4,
                                         path=path.name, duration=.6))
        before = json.dumps(self.source)
        result = render(self.source, self.root, self.root/"test file", start=.2, end=.8)
        self.assertEqual(json.dumps(self.source), before)
        frames = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                          "-count_frames", "-show_entries", "stream=nb_read_frames",
                                          "-of", "csv=p=0", str(result)])
        self.assertEqual(int(frames), 15)
        sound = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(result),
                                         "-ac", "1", "-f", "s16le", "pipe:1"])
        self.assertAlmostEqual(len(sound) // 2, 28800, delta=1024)
        self.assertFalse(any(sound[:12000]))
        self.assertTrue(any(sound[22000:36000]))


if __name__ == "__main__":
    unittest.main()
