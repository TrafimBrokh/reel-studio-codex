"""Reference matching uses synthetic video and noise, no user media or online services."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from project import validate
from stylematch import allocate, levels, titles


class StyleMatch(unittest.TestCase):
    def test_reference_to_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ff = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i"]
            subprocess.run(ff+["color=red:s=96x128:d=1:r=30[r];color=blue:s=96x128:d=1:r=30[b];"
                               "[r][b]concat=n=2:v=1:a=0", "-f", "lavfi", "-i",
                               "anoisesrc=d=2:seed=123:r=48000,volume='if(lt(t,1),0.05,1)':eval=frame",
                               "-c:v", "libx264", "-c:a", "aac", "ref.mp4"], cwd=root, check=True)
            subprocess.run(ff+["color=gray:s=96x128:d=3:r=30", "-c:v", "libx264", "my source.mp4"],
                           cwd=root, check=True)
            subprocess.run(ff+["anoisesrc=d=2:seed=456:r=48000", "my audio.wav"], cwd=root, check=True)
            (root/"copy.srt").write_text("1\n00:00:00,100 --> 00:00:00,900\nNew copy\n")
            cmd = [sys.executable, "-B", str(S/"stylematch.py"), "ref.mp4", "my source.mp4",
                   "--captions", "copy.srt", "--no-text-scan", "--bed", "my audio.wav",
                   "--out", "my edit"]
            subprocess.run(cmd, check=True, cwd=root, stdout=subprocess.DEVNULL)
            out = root/"my edit"
            raw = (out/"project.json").read_text()
            self.assertNotIn("ref.mp4", raw)
            clips = validate(json.loads(raw), out)["clips"]
            self.assertEqual([(c["duration"], c["offset"], c["effect"]) for c in clips[:2]],
                             [(1, 0, "warm"), (1, 2, "cool")])
            self.assertEqual(clips[2]["text"], "New copy")
            self.assertEqual(Path(clips[3]["path"]), (out/"bed.wav").resolve())
            envelope = levels(out/"bed.wav")
            self.assertGreater(envelope[3]-envelope[0], 15)
            self.assertNotEqual(subprocess.run(cmd, cwd=root, capture_output=True).returncode, 0)
            self.assertEqual((out/"project.json").read_text(), raw)

    def test_short_sources_and_caption_layout(self):
        shots = [dict(startFrame=0, frames=60, textBox=[.5, .25, .045])]
        inputs = [dict(kind="video", duration=1) for _ in range(2)]
        self.assertEqual([(i, a, n) for i, a, n, _ in allocate(shots, inputs)], [(0, 0, 30), (1, 30, 30)])
        with self.assertRaisesRegex(ValueError, "more footage"):
            allocate(shots, inputs[:1])
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"source.srt"
            file.write_text("1\n00:00:00,500 --> 00:00:01,100\nCaption\n")
            first = next(titles(file, shots, 1080, 1920))
            self.assertEqual(first["y"], .25)
            self.assertEqual(first["fontSize"], 95)


if __name__ == "__main__":
    unittest.main()
