"""Check camera crop decisions without requiring Vision or a real face."""
import copy
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import adaptive_open_framing as framing


class OpeningFramingTests(unittest.TestCase):
    def setUp(self):
        self.clip = dict(kind="video", id="base", path=str(Path("take.mov").absolute()),
                         track=0, at=2, duration=5, speed=1.5, offset=7)
        self.project = dict(fps=30, width=1080, height=1920, clips=[self.clip])
        self.proposal = dict(id="base", at=3, duration=1, keyframes=[dict(t=1.2, scale=1.05)])
        self.face = dict(x=.40, y=.23, w=.20, h=.24, confidence=.97)
        self.good = dict(faces=[self.face])

    def test_three_bounded_source_samples_privately_removed(self):
        def decode(command, **kwargs):
            self.assertEqual(command[command.index("-protocol_whitelist") + 1], "file")
            self.assertEqual(command[command.index("-frames:v") + 1], "1")
            self.assertGreater(kwargs["timeout"], 0)
            Image.new("RGB", (270, 480)).save(command[-1])

        original = copy.deepcopy(self.project)
        with patch.object(subprocess, "run", side_effect=decode) as run, patch.object(
                framing.talking_vision, "detect_faces", return_value=[self.good] * 3) as detect:
            self.assertEqual(framing.check(self.project, self.proposal), "clear")
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual([float(c[c.index("-ss") + 1]) for c in commands], [8.5, 9.25, 9.95])
        self.assertTrue(all(not p.exists() for p in detect.call_args.args[0]))
        self.assertEqual(original, self.project)

    def test_any_missing_ambiguous_or_edge_sample_vetoes_the_move(self):
        for row in (dict(faces=[]), dict(faces=[self.face] * 2), dict(error="offline", faces=[]),
                    dict(faces=[dict(self.face, confidence=.1)]), dict(faces=[dict(self.face, y=.09)])):
            with self.subTest(row=row), patch.object(framing, "_sample", return_value=(270, 480)), \
                    patch.object(framing.talking_vision, "detect_faces", return_value=[self.good, row, self.good]):
                self.assertNotEqual(framing.check(self.project, self.proposal), "clear")

    def test_landscape_crop_and_contain_have_different_bounds(self):
        face = dict(self.face, w=.30, x=.35, h=.45)
        with patch.object(framing, "_sample", return_value=(960, 540)), patch.object(
                framing.talking_vision, "detect_faces", return_value=[dict(faces=[face])] * 3):
            self.assertEqual(framing.check(self.project, self.proposal), "unsafe")
            self.clip["fit"] = "contain"
            self.assertEqual(framing.check(self.project, self.proposal), "clear")

    def test_native_caption_band_protects_face_even_between_samples(self):
        self.project.update(width=270, height=480)
        caption = dict(kind="text", caption=True, y=.73, fontSize=19, text="Hello", at=3, duration=2)
        self.project["clips"].append(caption)
        with patch.object(framing, "_sample", return_value=(270, 480)), patch.object(
                framing.talking_vision, "detect_faces") as detect, patch(
                "compositor._text", return_value=(b"", (220, 64), (110, 32))):
            detect.return_value = [dict(faces=[dict(self.face, x=.3, y=.5, w=.4, h=.3)])] * 3
            self.assertEqual(framing.check(self.project, self.proposal), "unsafe")
            caption.update(at=3.25, duration=.1)
            self.assertEqual(framing.check(self.project, self.proposal), "unsafe")
            detect.return_value = [dict(faces=[dict(self.face, y=.28, h=.22)])] * 3
            self.assertEqual(framing.check(self.project, self.proposal), "clear")
            caption["rotation"] = 10
            self.assertEqual(framing.check(self.project, self.proposal), "unknown")

    def test_mask_and_short_or_unavailable_samples_fail_closed(self):
        with patch.object(framing, "_sample", side_effect=subprocess.TimeoutExpired("ffmpeg", 12)) as sample:
            self.assertEqual(framing.check(self.project, dict(self.proposal, duration=.05)), "unknown")
            self.clip["mask"] = "circle"
            self.assertEqual(framing.check(self.project, self.proposal), "unknown")
            sample.assert_not_called()
            self.clip["mask"] = "none"
            self.assertEqual(framing.check(self.project, self.proposal), "unknown")


if __name__ == "__main__":
    unittest.main()
