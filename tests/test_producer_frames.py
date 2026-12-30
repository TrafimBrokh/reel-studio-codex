"""Offline inspection assets from short, irregular and silent video exports."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import producer_frames as review


class ProducerFrames(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.movie = self.root / "private export.mp4"
        self.out = self.root / "for review"

    def render(self, frames=100, *, audio=False, vfr=False):
        args = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=100x160:r=20"]
        if audio:
            # Presence of a stream doesn't imply the track includes dialogue.
            args.extend(["-f", "lavfi", "-i", "anullsrc=cl=mono:r=44100", "-c:a", "aac"])
        vf = "drawbox=color=white:t=fill:enable='not(mod(n,2))'"
        if vfr:
            vf += ",setpts='if(eq(N,0),0,if(eq(N,1),2,if(eq(N,2),8,18)))'"
        subprocess.run(args + ["-frames:v", str(frames), "-vf", vf, "-vsync", "0",
                               "-c:v", "libx264", str(self.movie)], check=True)

    def test_timing_sheet_and_listening(self):
        self.render(audio=True)
        before = self.movie.read_bytes()
        data = review.create(self.movie, self.out, hotspots=[1.04, 1.04, 4.999])
        self.assertEqual(self.movie.read_bytes(), before)
        manifest = (self.out / "frames.json").read_text()
        notes = (self.out / data["notes"]).read_text()
        self.assertEqual(json.loads(manifest), data)
        self.assertNotIn("private export", notes + manifest)
        self.assertIn(data["sheet"], notes)
        self.assertIn("не анализировалось", notes)
        self.assertTrue(data["hasAudio"])
        self.assertEqual(len(data["listening"]), 5)
        for cue in data["listening"]:
            self.assertTrue(0 <= cue["start"] < cue["end"] <= data["duration"])
        frames = data["frames"]
        self.assertEqual(len(frames), 12)
        self.assertEqual(len({f["index"] for f in frames}), 12)
        self.assertEqual(frames[0]["index"], 0)
        self.assertEqual(frames[-1]["index"], 99)
        self.assertEqual([f["index"] for f in frames if f["focus"]], [20, 99])
        self.assertGreaterEqual(sum(f["role"] == "opening" for f in frames), 4)
        self.assertEqual(frames[-1]["role"], "ending")
        with Image.open(self.out / data["sheet"]) as sheet:
            self.assertGreater(sheet.width, 1000)
            sheet.verify()
        for row in frames:
            self.assertEqual(row["seconds"], row["index"]/20)
            self.assertIn(row["file"], notes)
            with Image.open(self.out / row["file"]) as image:
                self.assertEqual(image.size, (100, 160))
                self.assertEqual(image.convert("L").getpixel((50, 80)) > 128, row["index"] % 2 == 0)
        with self.assertRaises(FileExistsError):
            review.create(self.movie, self.out)
        self.assertEqual(notes, (self.out / data["notes"]).read_text())

    def test_cli_uses_real_variable_frame_times(self):
        self.render(4, vfr=True)
        result = subprocess.run([sys.executable, "-B", str(S/"producer_frames.py"), str(self.movie),
                                 "--out", str(self.out), "--at", ".39"], check=True, capture_output=True)
        self.assertEqual(json.loads(result.stdout)["frames"], 4)
        data = json.loads((self.out / "frames.json").read_text())
        self.assertEqual([f["seconds"] for f in data["frames"]], [0, .1, .4, .9])
        self.assertTrue(data["frames"][1]["focus"])
        self.assertFalse(data["hasAudio"])
        self.assertEqual(data["listening"], [])
        self.assertIn("Звуковой дорожки нет", (self.out / data["notes"]).read_text())

    def test_one_picture(self):
        self.render(1)
        data = review.create(self.movie, self.out)
        self.assertEqual(len(data["frames"]), 1)
        self.assertEqual(data["frames"][0]["seconds"], 0.)

    def test_hotspots_and_opening(self):
        frames = review._select([i/10 for i in range(1000)], 12, [12.5, 80])
        self.assertEqual(len(frames), 12)
        self.assertEqual([f["seconds"] for f in frames if f["focus"]], [12.5, 80])
        self.assertGreaterEqual(sum(f["seconds"] <= 4 for f in frames), 4)
        self.assertEqual(frames[-1]["seconds"], 99.9)

    def test_rejects_bad_requests_without_output(self):
        self.render(4)
        for params in ({"count": 3}, {"count": 25}, {"count": 4.1}, {"count": True},
                       {"hotspots": [0]*7}, {"count": 4, "hotspots": [0, .1]},
                       {"hotspots": [-1]}, {"hotspots": [float("nan")]}, {"hotspots": [True]},
                       {"hotspots": [.2]}, {"hotspots": "0"}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                review.create(self.movie, self.out, **params)
        with patch.object(review, "_timestamps", side_effect=subprocess.TimeoutExpired("ffprobe", 1)):
            with self.assertRaises(ValueError):
                review.create(self.movie, self.out)
        with patch.object(review, "media_info", return_value=dict(kind="video", duration=1801)):
            with self.assertRaises(ValueError):
                review.create(self.movie, self.out)
        self.assertFalse(self.out.exists())
        self.out.symlink_to(self.root/"missing")
        with self.assertRaises(FileExistsError):
            review.create(self.movie, self.out)
        self.assertFalse((self.root/"missing").exists())


if __name__ == "__main__":
    unittest.main()
