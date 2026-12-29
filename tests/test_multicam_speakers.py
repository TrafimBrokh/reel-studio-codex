"""Offline speaker-directed multicamera cuts and synchronization."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import write_srt
from project import validate
from speaker_angles import plan, turns


class SpeakerCuts(unittest.TestCase):
    def test_interjections_pauses_and_coverage(self):
        cameras = {1: (None, -5, 5, 80), 2: (None, 0, 0, 120)}
        # Short words form one shot. A brief interruption should not flash camera 2.
        events = [(0, 15, 1), (20, 45, 1), (45, 51, 2), (51, 84, 1), (94, 120, 2)]
        self.assertEqual(plan(events, 120, cameras, 0, 18, 8), [(5, 80, 1), (94, 120, 2)])
        # A requested cut with only five available frames is suppressed.
        self.assertEqual(plan([(75, 120, 1)], 120, cameras, 0, 18, 8), [])
        self.assertEqual(plan([(30, 60, 1)], 120, cameras, 2, 18, 8),
                         [(0, 30, 2), (30, 60, 1), (60, 120, 2)])

    def test_invalid_turns_and_fallback(self):
        first = dict(start=0, end=1, speaker="guest")
        for rows in [[], {}, [None], [first, first], [dict(first, start=-1)],
                     [dict(first, end=3)], [dict(first, end=float("nan"))],
                     [dict(first, speaker=True)], [dict(first, speaker="")]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                turns(rows, 60, {}, {}, 0)
        events, labels = turns([first], 60, {"host": 0}, {1: None}, 1)
        self.assertEqual((events, labels), ([(0, 30, 1)], {"guest": 1}))


class SpeakerCLI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        # Three cues, two distinct synthetic pitches and no external media.
        audio = ("sine=f=110:d=1[a];sine=f=205:d=1[b];sine=f=110:d=1[c];"
                 "[a][b][c]concat=n=3:v=0:a=1")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=96x128:d=3",
                        "-f", "lavfi", "-i", audio, "-c:v", "libx264", "-c:a", "aac",
                        "main camera.mp4"], cwd=cls.root, check=True)
        (cls.root/"second camera.mp4").write_bytes((cls.root/"main camera.mp4").read_bytes())
        for name, shift in [("primary", 0), ("second", 6)]:
            write_srt([(a+shift, a+shift+24, text) for a, text in
                       [(0, "Opening statement"), (30, "Guest response"), (60, "Last question")]],
                      cls.root/f"{name}.srt")
        (cls.root/"checked turns.json").write_text(json.dumps([
            dict(start=0, end=1, speaker="host"), dict(start=1, end=2, speaker="guest"),
            dict(start=2, end=3, speaker="host")]))

    def run_cli(self, output, *options, fail=False):
        cmd = [sys.executable, "-B", str(S/"multicam.py"), "main camera.mp4", "primary.srt",
               "--angle", "second camera.mp4", "second.srt", *options, "-o", output]
        result = subprocess.run(cmd, cwd=self.root, text=True, capture_output=True)
        path = self.root/output
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(path.exists())
            self.assertNotIn("Traceback", result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        project = json.loads(path.read_text())
        self.assertEqual(project["speakerSwitch"], json.loads(result.stdout)["speakerSwitch"])
        self.assertTrue(all(not Path(c["path"]).is_absolute() for c in project["clips"]))
        return validate(project, path.parent)["clips"], project["speakerSwitch"]

    def test_estimate_from_primary_audio(self):
        clips, report = self.run_cli("draft/project.json", "--auto-speakers", "2")
        self.assertTrue(report["estimated"])
        self.assertEqual(report["speakerAngles"], {"1": 0, "2": 1})
        main, guest = clips
        self.assertEqual((main["volume"], main["duration"], main["track"]), (1, 3, 0))
        self.assertEqual((guest["volume"], guest["track"]), (0, 1))
        self.assertEqual((guest["at"], guest["offset"], guest["duration"]), (1, 1.2, 1))

    def test_checked_labels_and_adjustment(self):
        clips, report = self.run_cli("checked.json", "--speakers", "checked turns.json",
                                     "--speaker-angle", "guest", "1", "--nudge", "1", "-0.1")
        self.assertFalse(report["estimated"])
        self.assertEqual(report["speakerAngles"], {"host": 0, "guest": 1})
        self.assertEqual((clips[1]["at"], clips[1]["offset"], clips[1]["duration"]), (1, 1.1, 1))
        clips, report = self.run_cli("primary.json", "--speakers", "checked turns.json",
                                     "--speaker-angle", "guest", "1", "--min-shot", "2")
        self.assertEqual((len(clips), report["overlayShots"]), (1, 0))

    def test_bad_options(self):
        labels = ["--speakers", "checked turns.json"]
        for options in [["--hold-gap", "1"], labels+["--every", "3"],
                        labels+["--speaker-angle", "guest", "2"],
                        labels+["--speaker-angle", "guest", "1", "--speaker-angle", "guest", "0"],
                        labels+["--min-shot", "0"], labels+["--hold-gap", "-.1"]]:
            with self.subTest(options=options):
                self.run_cli("invalid.json", *options, fail=True)


if __name__ == "__main__":
    unittest.main()
