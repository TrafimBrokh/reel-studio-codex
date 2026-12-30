"""Exercise opening review against known picture and sound transitions offline."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/opening_review.py"


class OpeningReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.movie = root / "tiny export.mp4"
        self.out = root / "local review"
        self.command = [sys.executable, "-B", str(SCRIPT), str(self.movie),
                        "--out", str(self.out), "--rest-every", "1"]

    def review(self, video, *extra):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", video,
                        *extra, "-c:v", "libx264", str(self.movie)], check=True)
        result = subprocess.run(self.command, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads((self.out / "review.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads(result.stdout), data)
        return data

    def test_paginated_body_covers_ending_and_bounds_long_exports(self):
        for duration, step in [(74, 1), (191, 2)]:
            data = self.review(f"testsrc2=s=96x160:r=4:d={duration}")
            expected = list(range(8, duration, step))
            self.assertEqual(data["rest_every"], step)
            self.assertEqual([x["time_s"] for x in data["rest_frames"]], expected)
            self.assertEqual(data["rest_sheets"], ["rest.jpg", "rest-2.jpg", "rest-3.jpg"])
            notes = (self.out / "review.md").read_text()
            for name in data["rest_sheets"]:
                self.assertIn(name, notes)
                with Image.open(self.out / name) as sheet:
                    sheet.verify()
            self.assertIn(data["rest_frames"][-1]["file"], notes)
            self.out = self.out.with_name("longer")
            self.movie = self.movie.with_name("longer.mp4")
            self.command[3] = str(self.movie)
            self.command[5] = str(self.out)

    def test_quarter_seconds_cut_tail_and_sound(self):
        data = self.review(
            "color=blue:s=96x160:r=12:d=11,drawbox=color=yellow:t=fill:enable='gte(t,1)'",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=10.4,adelay=600",
            "-c:a", "aac")
        frames = data["frames"]
        self.assertEqual([row["time_s"] for row in frames], [i / 4 for i in range(32)])
        self.assertEqual([row["time_s"] for row in data["rest_frames"]], [8, 9, 10])
        self.assertEqual(data["visual"]["cut_candidates_s"], [1])
        for row in frames + data["rest_frames"]:
            with Image.open(self.out / row["file"]) as image:
                red, _, blue = image.convert("RGB").getpixel((image.width // 2, image.height // 2))
                self.assertEqual(blue > red, row["time_s"] < 1, row)
        for key in ("sheet", "rest_sheet"):
            with Image.open(self.out / data[key]) as sheet:
                sheet.verify()
        # Tone begins at 600 ms, inside the window starting at 500 ms.
        self.assertEqual(data["audio"]["status"], "ok")
        self.assertEqual(data["audio"]["onset_s"], 0.5)
        self.assertEqual(len(data["audio"]["windows_dbfs"]), 32)

    def test_delayed_anamorphic_picture_and_silent_audio(self):
        data = self.review("color=white:s=120x160:r=8:d=2",
                           "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=3",
                           "-vf", "setsar=3/4,setpts=PTS+1/TB", "-vsync", "0", "-c:a", "aac")
        self.assertEqual(data["video_start_s"], 1)
        self.assertEqual([f["time_s"] for f in data["frames"]], [1 + i / 4 for i in range(8)])
        self.assertEqual(data["audio"]["status"], "ok")
        self.assertIsNone(data["audio"]["onset_s"])
        with Image.open(self.out / data["frames"][0]["file"]) as image:
            self.assertEqual(image.size, (90, 160))

    def test_very_first_frame_and_review_links(self):
        data = self.review("color=black:s=96x160:r=24:d=0.5,drawbox=color=white:t=fill:enable='eq(n,0)'")
        self.assertGreater(data["frames"][0]["mean_luma"], 245)
        self.assertLess(data["frames"][1]["mean_luma"], 10)
        self.assertEqual(data["visual"]["cut_candidates_s"], [0.25])
        notes = (self.out / data["notes"]).read_text(encoding="utf-8")
        self.assertNotIn(self.movie.name, notes)
        self.assertTrue(data["review_requests"])
        for request in data["review_requests"]:
            self.assertIn(request["question"], notes)
            self.assertIn(request["file"], notes)
            self.assertTrue((self.out / request["file"]).is_file())

    def test_short_video_without_audio_and_existing_report(self):
        data = self.review("color=white:s=96x160:r=12:d=0.75")
        self.assertEqual([row["time_s"] for row in data["frames"]], [0, 0.25, 0.5])
        self.assertEqual(data["rest_frames"], [])
        self.assertIsNone(data["rest_sheet"])
        self.assertEqual(data["audio"]["status"], "no_audio")
        self.assertIsNone(data["audio"]["onset_s"])
        report = self.out / "review.json"
        report.write_bytes(b"keep this edit")
        retry = subprocess.run(self.command, capture_output=True, timeout=30)
        self.assertNotEqual(retry.returncode, 0)
        self.assertEqual(report.read_bytes(), b"keep this edit")


if __name__ == "__main__":
    unittest.main()
