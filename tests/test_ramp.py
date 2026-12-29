"""Speed curve geometry, frame sampling, pitch and picture/sound alignment."""
import array
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from ramp import Curve, render


def ff(*args):
    return subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", *args])


def frames(path):
    raw = ff("-i", path, "-vf", "scale=2:2", "-pix_fmt", "gray", "-f", "rawvideo", "-")
    return [int(x > 160) for x in raw[::4]]


class RampTest(unittest.TestCase):
    def test_map(self):
        curve = Curve("0:1,1:2,2:0.5", 3)
        self.assertAlmostEqual(curve.source(math.log(1.5)), .5)
        self.assertAlmostEqual(curve.ends[-1], math.log(2)+math.log(4)/1.5+2)
        self.assertAlmostEqual(curve.source(curve.ends[-1]-1), 2.5)
        for key in ["1:1", "0:1,0:2", "0:0", "0:nan", "0:1,4:2", "0:1,1:2,.2:3"]:
            with self.assertRaises(ValueError):
                Curve(key, 3)

    def test_frame_grid_and_no_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source here.mp4", Path(tmp)/"regular.mp4"
            ff("-f", "lavfi", "-i", "color=black:s=128x72:r=30:d=1,"
               "drawbox=color=white:t=fill:enable='not(mod(n,2))'", "-c:v", "libx264", src)
            self.assertFalse(render(src, "0:1", dst)["audio"])
            self.assertEqual(frames(src), frames(dst))
            with self.assertRaises(ValueError):
                render(src, "0:1", dst)
            slow = Path(tmp)/"slow.mp4"
            render(src, "0:0.25", slow)
            self.assertEqual(frames(slow), [v for v in frames(src) for _ in range(4)])

    def test_sound_and_flash(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"sound.mp4", Path(tmp)/"ramp.mp4"
            ff("-f", "lavfi", "-i", "color=black:s=128x72:r=60:d=3,"
               "drawbox=color=white:t=fill:enable='between(t,1,1.8)'", "-f", "lavfi", "-i",
               r"aevalsrc=0.4*sin(2*PI*440*t)*between(t\,1\,1.8):s=48000:d=3",
               "-c:v", "libx264", "-c:a", "aac", src)
            info = render(src, "0:1,1:2,2:0.5", dst)
            self.assertTrue(info["audio"])
            self.assertEqual(info["frames"], round((math.log(2)+math.log(4)/1.5+2)*30))
            visual = frames(dst)
            self.assertEqual(len(visual), info["frames"])
            self.assertAlmostEqual(visual.index(1)/30, math.log(2), delta=1/30)
            samples = array.array('h', ff("-i", dst, "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))
            onset = next(i for i, x in enumerate(samples) if abs(x) > 400)/48000
            self.assertAlmostEqual(onset, math.log(2), delta=.035)
            self.assertAlmostEqual(len(samples)/48000, info["duration"], delta=.025)
            window = samples[round(.76*48000):round(1.16*48000)]
            hz = sum(a <= 0 < b for a,b in zip(window, window[1:]))/.4
            self.assertAlmostEqual(hz, 440, delta=8)
            self.assertFalse(render(src, "0:2", Path(tmp)/"muted.mp4", mute=True)["audio"])

    def test_freeze_mapping_and_fitted_duration(self):
        curve = Curve("0:1:0.1,1:1:0.5,2:1:0.25", 2, target=1.85)
        self.assertAlmostEqual(curve.ends[-1], 1.85)
        self.assertEqual(curve.points[1], [1, 2, .5])
        for output, source in [(.05, 0), (.35, .5), (.7, 1), (1.1, 1), (1.35, 1.5), (1.84, 2)]:
            self.assertAlmostEqual(curve.source(output), source)
        self.assertAlmostEqual(Curve("0:20", 2).ends[-1], .1)
        for invalid in ("0:21", "0:1:-1", "0:1:nan", "0:1:1:2", [[0, True]], [[0, 1, None]]):
            with self.assertRaises(ValueError):
                Curve(invalid, 1)
        for target in (.1, 1, 10):
            with self.assertRaises(ValueError):
                Curve("0:1:1", 1, target)

    def test_trimmed_flash_impulses_and_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source clip.mov", Path(tmp)/"result.mp4"
            ff("-f", "lavfi", "-i", "color=black:s=128x72:r=25:d=4,"
               "drawbox=color=white:t=fill:enable='eq(n,70)+eq(n,80)'", "-f", "lavfi", "-i",
               r"aevalsrc=0.8*(eq(n\,124800)+eq(n\,153600)):s=48000:d=4",
               "-c:v", "libx264", "-c:a", "pcm_s16le", src)
            info = render(src, "0:1,0.4:1:0.32", dst, fps=25, offset=2.4, length=1.2)
            self.assertEqual(info["frames"], 38)
            self.assertEqual(frames(dst), [0]*10+[1]*9+[0]*9+[1]+[0]*9)
            samples = array.array('h', ff("-i", dst, "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))
            for center in (.2, 1.12):
                start = round((center-.1)*48000)
                window = samples[start:start+9600]
                self.assertGreater(max(window), 1000)
                self.assertAlmostEqual(window.index(max(window))/48000, .1, delta=.002)
            self.assertLess(max(map(abs, samples[21000:33000])), 30)

    def test_high_speed_freeze_on_unsampled_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"fast.mov", Path(tmp)/"out.mp4"
            ff("-f", "lavfi", "-i", "color=black:s=128x72:r=30:d=2,"
               "drawbox=color=white:t=fill:enable='eq(n,15)'", "-c:v", "libx264", src)
            render(src, "0:20,0.51:20:0.2", dst)
            self.assertEqual(frames(dst), [0]+[1]*6+[0]*2)
