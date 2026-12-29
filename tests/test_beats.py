"""Beat timing, source selection and CLI regression checks with synthetic clicks."""
import array
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from beats import detect, envelope, sequence
from project import validate


class BeatTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="reel pulse ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.audio = self.root/"удары.wav"
        self.out = self.root/"edit one"/"cuts.json"

    def clicks(self, pulses):
        samples = array.array("h", [0]*32000)
        for t, amplitude in pulses:
            start = round(t*8000)
            samples[start:start+16] = array.array("h", [amplitude]*16)
        with wave.open(str(self.audio), "wb") as file:
            file.setparams((1, 2, 8000, 0, "NONE", "NONE"))
            file.writeframes(samples.tobytes())

    def cli(self, *args, success=True):
        result = subprocess.run([sys.executable, "-B", str(S/"beats.py"), self.audio.name, *args,
                                 "-o", str(self.out)], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result

    def test_tempo_change_and_stride(self):
        pulses = [0, .5, 1, 1.5, 2, 2.4, 2.8, 3.2, 3.6]
        self.clicks([(t, 25000) for t in pulses] + [(.24, 2000), (1.19, 8000), (3.4, 11000)])
        self.assertEqual(detect(envelope(self.audio, 0, 4)), pulses)
        for name in ("first shot", "second"):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=blue:s=96x128:r=30:d=3", "-c:v", "libx264", name+".mp4"],
                           cwd=self.root, check=True)
        self.cli("first shot.mp4", "second.mp4", "--stride", "2", "--pace", "2:1")
        data = json.loads(self.out.read_text())
        self.assertEqual(data["beatSync"]["cutFrames"], [30, 60, 72, 84, 96, 108])
        clips = validate(data, self.out.parent)["clips"]
        self.assertEqual(clips[-1]["duration"], 4)
        self.assertEqual(clips[-1]["kind"], "audio")
        self.assertTrue(all(not c["volume"] for c in clips[:-1]))
        self.assertEqual(clips[2]["offset"], 1.)
        self.assertTrue(all(not Path(c["path"]).is_absolute() for c in data["clips"]))
        self.cli("first shot.mp4", success=False)
        self.assertEqual(json.loads(self.out.read_text()), data)

    def test_index_start_and_reuse(self):
        self.clicks([(t/2, 20000) for t in range(8)])
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=red:s=96x128:r=30:d=2", "-c:v", "libx264", "scene.mp4"],
                       cwd=self.root, check=True)
        row = dict(path="scene.mp4", start=.5, end=1, labels=["cloud"], ocr="", speech="")
        index = {"scenes": [dict(row, labels=["lake"], start=0), row]}
        (self.root/"index.json").write_text(json.dumps(index))
        options = ["--index", "index.json", "--query", "cloud", "--start", "1", "--duration", "2"]
        self.assertIn("No available shot", self.cli(*options, success=False).stderr)
        self.assertFalse(self.out.exists())
        self.cli(*options, "--reuse")
        clips = validate(json.loads(self.out.read_text()), self.out.parent)["clips"]
        self.assertEqual([c["offset"] for c in clips], [.5]*4 + [1.])

    def test_silence_and_short_sources(self):
        self.clicks([])
        self.assertEqual(detect(envelope(self.audio, 0, 4)), [])
        with self.assertRaises(ValueError):
            sequence([("short.mp4", "video", 0., .1)], [0, 30], 30, "contain", True)
