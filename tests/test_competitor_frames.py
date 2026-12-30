"""Offline sampling of a competitor's opening seconds from a supplied clip."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from competitor_frames import frames


class CompetitorFrames(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.clip = Path(temp.name) / "private source.mp4"
        self.out = Path(temp.name) / "opening sheets"
        self.out.mkdir()

    def render(self, count=40):
        # Red first second, green until 3s, then magenta outside the opening.
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=90x160:r=10",
            "-vf", "drawbox=color=lime:t=fill:enable='gte(n,10)',"
                   "drawbox=color=magenta:t=fill:enable='gte(n,30)'",
            "-frames:v", str(count), "-c:v", "libx264", str(self.clip),
        ], check=True, timeout=15)

    def test_only_opening_frames_appear(self):
        self.render()
        before = self.clip.read_bytes()
        result = frames(self.clip, self.out, "sample-1")
        self.assertEqual(self.clip.read_bytes(), before)
        self.assertEqual(result["sheet"], "sample-1.jpg")
        times = result["times"]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(len(times), 4)
        self.assertTrue(all(round(t, 1) == t for t in times))  # 10 fps
        self.assertEqual(times[0], 0)
        self.assertTrue(1 <= times[-1] < 3)
        with Image.open(self.out / result["sheet"]) as sheet:
            thumbnail = sheet.convert("RGB").resize((64, 64))
            pixels = [color for _, color in thumbnail.getcolors(64 * 64)]
        self.assertTrue(any(r > 180 and g < 70 and b < 70 for r, g, b in pixels))
        self.assertTrue(any(g > 180 and r < 70 and b < 70 for r, g, b in pixels))
        self.assertFalse(any(r > 180 and g < 70 and b > 180 for r, g, b in pixels))

    def test_single_frame(self):
        self.render(count=1)
        result = frames(self.clip, self.out, "short")
        self.assertEqual(result["times"], [0.0])
        with Image.open(self.out / result["sheet"]) as image:
            image.verify()

    def assert_unavailable(self, stem):
        result = frames(self.clip, self.out, stem)
        self.assertIsNone(result["sheet"])
        self.assertEqual(result["times"], [])
        self.assertTrue(result["note"])
        self.assertNotIn(self.clip.name, result["note"])

    def test_corrupt_media_leaves_no_sheet(self):
        self.clip.write_bytes(b"invalid mp4")
        self.assert_unavailable("broken")
        self.assertEqual(list(self.out.iterdir()), [])

    def test_existing_sheet_and_path_escape(self):
        self.render(count=1)
        existing = self.out / "sample-1.jpg"
        existing.write_bytes(b"keep")
        self.assert_unavailable("sample-1")
        self.assertEqual(existing.read_bytes(), b"keep")
        self.assert_unavailable("../outside")
        self.assertFalse((self.out.parent / "outside.jpg").exists())


if __name__ == "__main__":
    unittest.main()
