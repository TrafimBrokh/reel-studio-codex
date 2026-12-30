"""Offline evidence from synthetic, locally supplied competitor clips."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from competitor_frames import frames, timeline


class CompetitorTimeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clip = self.root / "private source.mp4"
        self.out = self.root / "run %03d"
        self.out.mkdir()

    def render(self, seconds=8.1, *, extra=(), effects=()):
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi",
            "-i", f"color=red:s=90x160:r=10:d={seconds}", *extra, *effects,
            "-vsync", "0", "-c:v", "libx264", "-threads", "1", str(self.clip),
        ], check=True, timeout=15)

    def assert_gap(self, result):
        self.assertIsNone(result["sheet"])
        self.assertIsNone(result["duration"])
        self.assertEqual(result["samples"], [])
        self.assertTrue(result["note"])
        self.assertNotIn(self.clip.name, result["note"])

    def test_open_middle_and_last_frame_are_visible(self):
        # A longer silent audio track must not replace the real last video frame.
        self.render(extra=("-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono:d=9"),
                    effects=("-vf", "drawbox=color=lime:t=fill:enable='gte(n,10)',"
                                    "drawbox=color=magenta:t=fill:enable='eq(n,80)'"))
        before = self.clip.read_bytes()
        opening = frames(self.clip, self.out, "row-2")
        result = timeline(self.clip, self.out, "row-2")
        self.assertEqual(self.clip.read_bytes(), before)
        self.assertTrue((self.out / opening["sheet"]).is_file())
        self.assertIsNone(result["note"])
        self.assertAlmostEqual(result["duration"], 8.1)
        samples = result["samples"]
        self.assertEqual([s["time"] for s in samples], list(range(9)))
        self.assertEqual(len({s["file"] for s in samples}), 9)
        for i, sample in enumerate(samples):
            self.assertFalse(Path(sample["file"]).is_absolute())
            with Image.open(self.out / sample["file"]) as image:
                rgb = image.getpixel((image.width // 2, image.height // 2))
                expected = (1, 0, 0) if i == 0 else (1, 0, 1) if i == 8 else (0, 1, 0)
                self.assertEqual(tuple(c > 180 for c in rgb), expected)
        self.assertFalse(Path(result["sheet"]).is_absolute())
        with Image.open(self.out / result["sheet"]) as sheet:
            colors = [rgb for _, rgb in sheet.resize((64, 64)).getcolors(64 * 64)]
            self.assertTrue(any(r > 180 and g < 70 and b > 180 for r, g, b in colors))

    def test_variable_rate_and_nonzero_start(self):
        self.clip = self.clip.with_suffix(".mkv")
        # Frame times begin at 2 s and jump from 2.7 s to 3.2 s.
        self.render(1.7, effects=("-vf", r"setpts=PTS+20+4*gte(N\,8)", "-bf", "0"))
        result = timeline(self.clip, self.out, "vfr")
        self.assertAlmostEqual(result["duration"], 2.1)
        times = [s["time"] for s in result["samples"]]
        self.assertEqual(len(times), 9)
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual((times[0], times[-1]), (0.0, 2.0))
        self.assertTrue(all(t <= .7 or t >= 1.2 for t in times))
        self.assertTrue(all(abs(t - i / 4) <= .21 for i, t in enumerate(times)))

    def test_single_frame_and_existing_destination(self):
        self.render(.1)
        result = timeline(self.clip, self.out, "short")
        self.assertEqual([s["time"] for s in result["samples"]], [0.0])
        self.assertTrue(result["note"])
        sheet = self.out / result["sheet"]
        sheet.write_bytes(b"keep")
        self.assert_gap(timeline(self.clip, self.out, "short"))
        self.assertEqual(sheet.read_bytes(), b"keep")

    def test_reject_unsafe_paths_and_indirect_media(self):
        self.clip = self.root / "source.mp4"
        self.render(.8)
        alias = self.root / "alias.mp4"
        alias.symlink_to(self.clip)
        linked_out = self.root / "linked"
        linked_out.symlink_to(self.out, target_is_directory=True)
        self.assert_gap(timeline(alias, self.out, "alias"))
        self.assert_gap(timeline(self.clip, linked_out, "linked"))
        self.assert_gap(timeline(self.clip, self.out, "../escape"))
        self.assertFalse((self.root / "escape-timeline").exists())
        playlist = self.root / "fake.mp4"
        playlist.write_text("ffconcat version 1.0\nfile source.mp4\n", encoding="utf-8")
        self.assert_gap(timeline(playlist, self.out, "list"))
        self.assertEqual(list(self.out.iterdir()), [])

    def test_over_limit_and_failure_during_export_leave_no_partial_evidence(self):
        self.render(1.2)
        with patch("competitor_frames._LIMIT", 10):
            self.assert_gap(timeline(self.clip, self.out, "long"))
        with patch.object(Image.Image, "save", side_effect=[None, OSError("disk full")]) as save:
            self.assert_gap(timeline(self.clip, self.out, "partial"))
            self.assertEqual(save.call_count, 2)
        self.assertEqual(list(self.out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
