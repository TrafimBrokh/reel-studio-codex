"""Opening activity measurements on deterministic, lossless grayscale videos."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from adaptive_open_motion import measure


class AdaptiveOpenMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="opening samples ")
        cls.addClassCleanup(folder.cleanup)
        cls.source = Path(folder.name).resolve()/"local video.mkv"
        # Five seconds of black, five of white, then black and white alternating.
        values = [0] * 20 + [255] * 20 + [0, 255] * 10
        frames = b"".join(bytes([value]) * 32 * 32 for value in values)
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "rawvideo",
                        "-pix_fmt", "gray", "-s", "32x32", "-r", "4", "-i", "pipe:0",
                        "-c:v", "ffv1", "-threads", "1", str(cls.source)], input=frames, check=True)

    def clip(self, **changes):
        return dict(dict(kind="video", path=str(self.source), at=0, duration=5, track=0), **changes)

    def test_five_second_window_and_offsets(self):
        result = measure(dict(clips=[self.clip(duration=15), self.clip(at=5, path="unused")]))
        self.assertEqual(result, dict(status="measured", motion=0.0, samples=20, cuts=0))
        moving = measure(dict(clips=[self.clip(offset=10)]))
        self.assertEqual(moving["samples"], 20)
        self.assertAlmostEqual(moving["motion"], 1)

    def test_speed_and_weighted_noncut_pairs(self):
        fast = measure(dict(clips=[self.clip(offset=10, speed=2, duration=2)]))
        self.assertEqual(fast, dict(status="measured", motion=0.0, samples=8, cuts=0))
        # One still pair and three moving pairs, with a gap and an off-grid cut.
        result = measure(dict(clips=[self.clip(duration=.49), self.clip(at=.95, duration=1, offset=10)]))
        self.assertEqual(result, dict(status="measured", motion=.75, samples=6, cuts=1))

    def test_passage_splits_are_continuous_only_for_unchanged_picture(self):
        clips = [self.clip(at=a/30, offset=a/30, duration=(b-a)/30)
                 for a, b in ((0, 44), (44, 139), (139, 150))]
        self.assertEqual(measure(dict(clips=clips, fps=30)),
                         dict(status="measured", motion=0.0, cuts=0, samples=20))
        for change in (dict(offset=6), dict(speed=2), dict(scale=1.2), dict(fit="contain"),
                       dict(keyframes=[dict(t=0, x=.5)])):
            with self.subTest(change=change):
                altered = clips[:2] + [dict(clips[2], **change)]
                self.assertEqual(measure(dict(clips=altered))["cuts"], 1)

    def test_layer_visibility_and_two_cut_boundaries(self):
        overlay = self.clip(at=1, duration=2, offset=5, track=1)
        project = dict(clips=[self.clip(), overlay, self.clip(track=2, path="unused"),
                              self.clip(kind="audio", path="unused")])
        self.assertEqual(measure(project, track=2),
                         dict(status="measured", motion=0.0, cuts=2, samples=20))
        self.assertEqual(measure(project)["cuts"], 0)
        project["trackSettings"] = {"1": dict(hidden=True)}
        self.assertEqual(measure(project, track=2)["cuts"], 0)

    def test_no_usable_pairs_or_incomplete_decode(self):
        bad = self.source.with_name("invalid.mp4")
        bad.write_bytes(b"invalid")
        for clips in ([], [self.clip(duration=.1)], [self.clip(path=str(bad))],
                      [self.clip(offset=14)], [self.clip(offset=float("nan"))],
                      [self.clip(duration=1), self.clip(at=1, path="missing.mp4")]):
            with self.subTest(clips=clips):
                result = measure(dict(clips=clips))
                self.assertEqual(result["status"], "unknown")
                self.assertNotIn(str(self.source), str(result))

    def test_missing_inputs_never_spawn_and_timeouts_are_unknown(self):
        with patch("adaptive_open_motion.subprocess.run") as run:
            for path in ("https://example.invalid/clip.mov", str(self.source.with_name("missing.mp4"))):
                self.assertEqual(measure(dict(clips=[self.clip(path=path)]))["status"], "unknown")
            run.assert_not_called()
            run.side_effect = subprocess.TimeoutExpired("ffmpeg", 10)
            self.assertEqual(measure(dict(clips=[self.clip()]))["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
