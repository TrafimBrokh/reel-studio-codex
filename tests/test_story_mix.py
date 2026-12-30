"""Exercise story gain automation and the actual rendered bus with synthetic tones."""
from array import array
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from project import validate
from story_envelope import build_envelope


class StoryEnvelopeTests(unittest.TestCase):
    def test_speech_ducks_once_even_over_the_climax(self):
        clear = build_envelope(10, 5)
        speech = build_envelope(10, 5, [(4, 5.2), (5, 6)])
        for points, peak in ((clear, -14), (speech, -22)):
            times = [point["time"] for point in points]
            self.assertEqual(times, sorted(set(times)))
            self.assertEqual(points[0], {"time": 0, "db": None})
            self.assertEqual(points[-2], {"time": 10 - 1 / 48000, "db": None})
            self.assertEqual(points[-1], {"time": 10, "db": None})
            self.assertIn({"time": 5, "db": peak}, points)

    def test_bad_timing_or_gain_is_rejected(self):
        for kwargs in ({"duration": 0}, {"climax": 10}, {"climax": float("nan")},
                       {"dialogue": [(4, 3)]}, {"dialogue": [(False, 1)]},
                       {"bed_db": float("inf")}, {"bed_db": -2, "accent_db": 4}, {"duck_db": -1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                build_envelope(**{"duration": 10, "climax": 5, **kwargs})


def tone(path, frequency, seconds):
    # Both test signals repeat every 100 frames. Keep the two channels identical.
    period = array("h", (round(6000 * math.sin(math.tau * frequency * (n // 2) / 48000))
                         for n in range(200)))
    with wave.open(str(path), "wb") as stream:
        stream.setparams((2, 2, 48000, 0, "NONE", ""))
        stream.writeframes(period.tobytes() * (480 * seconds))


def amplitude(samples, frequency, time):
    """Measure one frequency in a 50 ms window containing whole periods of both."""
    middle = round(time * 48000)
    window = samples[middle - 1200:middle + 1200]
    return abs(sum(v * math.sin(math.tau * frequency * i / 48000)
                   for i, v in enumerate(window, middle - 1200))) * 2 / len(window)


class StoryMixTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="story mix ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = self.root / "source.json"
        self.out = self.root / "new edit"
        tone(self.root / "voice.wav", 480, 5)
        tone(self.root / "bed tone.wav", 960, 6)
        self.data = dict(version=2, fps=25, trackSettings={"0": {"mute": True}, "1": {"gain": .5}},
                         clips=[dict(id="speech", track=1, role="voice", kind="audio", at=0,
                                     duration=5, path="voice.wav", keyframes=[dict(t=2, x=.7)])])
        self.project.write_text(json.dumps(self.data))

    def cli(self, *args, succeeds=True):
        result = subprocess.run([sys.executable, "-B", SCRIPTS / "story_mix.py", self.project,
                                 "--bed", "bed tone.wav", "--climax", "3.5", "--out", self.out,
                                 *args], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, succeeds, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_editable_project_and_preview(self):
        source = self.project.read_bytes()
        words = [dict(text="One", start=1, end=1.8)]
        (self.root / "words.json").write_text(json.dumps(words))
        self.cli("--offset", ".5", "--words", "words.json", "--preview",
                 "--bed-db", "-20", "--accent-db", "6", "--duck-db", "10")
        self.assertEqual(self.project.read_bytes(), source)
        saved = validate(json.loads((self.out / "project.json").read_text()), self.out)
        original = validate(self.data, self.root)
        clips = {c["id"]: c for c in saved["clips"]}
        self.assertEqual(clips["speech"], original["clips"][0])
        self.assertEqual(saved["trackSettings"]["1"], {"gain": .5})
        bed = clips["story-bed"]
        self.assertNotIn(bed["track"], (0, 1))
        self.assertEqual((bed["at"], bed["duration"], bed["offset"]), (0, 5, .5))
        self.assertEqual(Path(bed["path"]), (self.root / "bed tone.wav").resolve())
        audit = json.loads((self.out / "story-mix.json").read_text())
        self.assertEqual((audit["duration"], audit["climax"]), (5, 3.5))
        self.assertEqual(audit["dialogue"], [[1, 1.8]])
        keys = bed["keyframes"]
        self.assertEqual(len(keys), len(audit["points"]))
        for key, point in zip(keys, audit["points"]):
            self.assertAlmostEqual(key["t"], point["time"])
            gain = 0 if point["db"] is None else 10 ** (point["db"] / 20)
            self.assertAlmostEqual(key["volume"], gain, places=5)

        with wave.open(str(self.out / "preview.wav")) as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getnframes()),
                             (48000, 2, 240000))
            samples = array("h", audio.readframes(audio.getnframes()))[::2]
        # A sustained voice should not trigger another round of side-chain ducking.
        for time, db in ((.6, -20), (1.4, -30), (3.5, -14)):
            self.assertAlmostEqual(amplitude(samples, 480, time), 3000, delta=10)
            self.assertAlmostEqual(amplitude(samples, 960, time), 6000 * 10 ** (db / 20), delta=20)
        self.assertAlmostEqual(amplitude(samples, 480, 4.93), 3000, delta=10)
        self.assertLess(amplitude(samples, 960, 4.93), 100)

    def test_no_implicit_duck_and_no_overwrite(self):
        self.cli()
        audit = json.loads((self.out / "story-mix.json").read_text())
        self.assertEqual(audit["dialogue"], [])
        self.assertFalse((self.out / "preview.wav").exists())
        before = (self.out / "project.json").read_bytes()
        self.cli("--bed-db", "-24", succeeds=False)
        self.assertEqual((self.out / "project.json").read_bytes(), before)

    def test_refusals_leave_no_partial_edit(self):
        self.cli("--offset", "2", succeeds=False)
        self.assertFalse(self.out.exists())
        duplicate, collision, solo = (deepcopy(self.data) for _ in range(3))
        duplicate["clips"][0]["path"] = "bed tone.wav"
        collision["clips"][0]["id"] = "story-bed"
        solo["trackSettings"]["1"]["solo"] = True
        for data in (duplicate, collision, solo):
            with self.subTest(project=data):
                self.project.write_text(json.dumps(data))
                self.cli(succeeds=False)
                self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
