"""Verify rendered pixels, alpha, timebase and track order with synthetic local media."""
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from compositor import render_video

W, H = 160, 120


@unittest.skipUnless(platform.system() == "Darwin" and shutil.which("swiftc"),
                     "Core Image requires macOS and Swift")
class CompositorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def media(self, name, frames, width=W, height=H):
        out = self.root/name
        subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
                        "-s", f"{width}x{height}", "-r", "30", "-i", "pipe:0",
                        "-c:v", "qtrle" if name.endswith(".mov") else "png", str(out)],
                       input=b"".join(frames), check=True)
        return str(out)

    def export(self, clips, frames, background="#000000"):
        project = dict(width=W, height=H, fps=30, background=background, clips=clips)
        out = self.root/"out.mp4"
        updates = []
        render_video(project, out, updates.append)
        self.assertEqual(updates[-1], 1)
        self.assertEqual(updates, sorted(updates))
        with self.assertRaises(FileExistsError):
            render_video(project, out)
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(out),
                                       "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
        self.assertEqual(len(raw), frames * W * H * 3)
        return raw

    def check_color(self, raw, frame, x, y, expected):
        pos = ((frame * H + y) * W + x) * 3
        actual = tuple(raw[pos:pos+3])
        self.assertTrue(all(abs(a-e) < 14 for a, e in zip(actual, expected)),
                        f"Frame {frame}, ({x},{y}) got {actual}, expected {expected}")

    def test_alpha_speed_and_audio_tail(self):
        # Source red at frames 0–5, green at 6–11, each with half alpha.
        red, green = bytes([255,0,0,128])*(W*H), bytes([0,255,0,128])*(W*H)
        alpha = self.media("Слой 1.mov", [red]*6+[green]*6)
        raw = self.export([
            dict(kind="video", track=1, at=1/30, offset=2/30, speed=2, duration=5/30, path=alpha),
            dict(kind="audio", track=0, at=0, duration=7/30),
        ], 7, "#0000FF")
        self.check_color(raw, 0, 60, 60, (0,0,255))
        self.check_color(raw, 1, 60, 60, (128,0,127))
        self.check_color(raw, 2, 60, 60, (128,0,127))
        self.check_color(raw, 3, 60, 60, (0,128,127))
        self.check_color(raw, 5, 60, 60, (0,128,127))
        self.check_color(raw, 6, 60, 60, (0,0,255))

    def test_tracks_mask_keyframes_and_fade(self):
        red = self.media("red.png", [bytes([255,0,0,255])*(W*H)])
        blue = self.media("blue.png", [bytes([0,0,255,255])*(W*H)])
        raw = self.export([
            dict(kind="image", path=red, track=1, at=0, duration=.5, scale=.5, mask="circle",
                 x=.7, fadeOut=.2, keyframes=[dict(t=0,x=.25), dict(t=.4,x=.75)]),
            dict(kind="image", path=blue, track=0, at=0, duration=.5),
        ], 15)
        self.check_color(raw, 0, 40, 60, (255,0,0))
        self.check_color(raw, 0, 14, 34, (0,0,255))
        self.check_color(raw, 6, 80, 60, (255,0,0))
        self.check_color(raw, 6, 40, 60, (0,0,255))
        self.check_color(raw, 12, 120, 60, (128,0,128))

    def test_mask_path_rotation_and_title(self):
        white = self.media("white.png", [bytes([255]*4)*(W*H)])
        clip = dict(kind="image", path=white, track=0, at=0, duration=.2,
                    rotation=90, maskPath=[[0,0],[.5,0],[.5,1],[0,1]])
        title = dict(kind="text", text="Тест", track=1, at=.1, duration=.1,
                     color="#FFFFFF", fontSize=24, x=.5, y=.75)
        raw = self.export([clip, title], 6)
        self.check_color(raw, 0, 80, 28, (255,255,255))
        self.check_color(raw, 0, 80, 90, (0,0,0))
        pixels = raw[(4*H+70)*W*3:(4*H+108)*W*3]
        self.assertGreater(sum(p > 180 for p in pixels), 90)

    def test_cover_contain_and_effects(self):
        red = bytes([255, 0, 0, 255])
        green = bytes([0, 255, 0, 255])
        row = red * W + green * W + red * W
        path = self.media("stripes.png", [row * H], width=3*W)
        clips = [
            dict(kind="image", path=path, track=0, at=i/30, duration=1/30,
                 fit="contain" if i == 1 else "cover", effect=effect)
            for i, effect in enumerate(("none", "none", "mono", "warm", "cool", "blur", "vivid"))
        ]
        raw = self.export(clips, 7)
        self.check_color(raw, 0, 20, 10, (0,255,0))
        self.check_color(raw, 1, 20, 10, (0,0,0))
        self.check_color(raw, 1, 20, 60, (255,0,0))
        pos = (2 * H + 60) * W * 3 + 80 * 3
        gray = raw[pos:pos+3]
        self.assertGreater(min(gray), 80)
        self.assertLess(max(gray)-min(gray), 5)


if __name__ == "__main__":
    unittest.main()
