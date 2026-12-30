"""Exercise local signal analysis with synthetic single-frequency test tones."""
import array
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/music_library.py"


class MusicFeel(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="signal analysis ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.manifest = self.root / "approved.json"
        self.library = self.root / "index/music-library.json"

    def tone(self, title, hz, level, seconds=6, **fields):
        rate = 16000
        samples = array.array("h", (round(32767 * level(i/rate) * math.sin(2*math.pi*hz*i/rate))
                                    for i in range(round(rate*seconds))))
        if sys.byteorder != "little":
            samples.byteswap()
        path = self.root / (title + ".wav")
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, rate, 0, "NONE", ""))
            stream.writeframes(samples.tobytes())
        return dict(path=path.name, title=title, licensed=True, **fields)

    def cli(self, *args, reject=False):
        result = subprocess.run([sys.executable, "-B", SCRIPT, *args], cwd=self.root,
                                capture_output=True, encoding="utf-8", timeout=30)
        self.assertNotIn("Traceback", result.stderr)
        if reject:
            self.assertNotEqual(result.returncode, 0, args)
            self.assertFalse(self.library.parent.exists())
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def analyze(self, *tracks):
        self.manifest.write_text(json.dumps(tracks), encoding="utf-8")
        self.cli("index", self.manifest, "--analyze", "-o", "index")
        return {t["title"]: t for t in json.loads(self.library.read_bytes())["tracks"]}

    def test_measured_pulses_and_bilingual_mood_ranking(self):
        rows = self.analyze(self.tone("A", 110, lambda t: .025),
                            self.tone("B", 2600, lambda t: .9 if t % .5 < .2 else 0, moods=[]))
        for row in rows.values():
            analysis = row["analysis"]
            self.assertEqual(analysis["method"], "signal-v1")
            self.assertAlmostEqual(analysis["analyzedSeconds"], 6, delta=.1)
            self.assertEqual(row["energy"], analysis["energy"])
            self.assertEqual(row["moods"], analysis["moods"])
            self.assertEqual(row["sources"]["energy"], "analysis")
            self.assertEqual(row["sources"]["moods"], "analysis")
            self.assertTrue(0 <= analysis["confidence"] <= 1)
        steady, pulses = rows["A"]["analysis"], rows["B"]["analysis"]
        for feature in ("brightness", "energy", "pulse", "rmsDb", "tempoConfidence"):
            self.assertGreater(pulses[feature], steady[feature], feature)
        self.assertAlmostEqual(pulses["tempoBpm"], 120, delta=4)
        for mood, expected in (("energetic", "B"), ("энергичный", "B"),
                               ("calm", "A"), ("спокойный", "A"),
                               ("high energy", "B"), ("low energy", "A")):
            with self.subTest(mood=mood):
                self.cli("suggest", self.library, "--topic", "demo", "--mood", mood, "-o", mood)
                picks = json.loads((self.root / mood / "music-suggestions.json").read_bytes())
                first, second = picks["matches"]
                self.assertEqual(first["title"], expected)
                self.assertGreater(first["score"], second["score"])
                self.assertEqual(first["analysis"], rows[expected]["analysis"])

    def test_level_change_uses_decibels_and_preserves_direction(self):
        rows = self.analyze(self.tone("up", 250, lambda t: .1 if t < 2 else .2, seconds=4),
                            self.tone("down", 250, lambda t: .2 if t < 2 else .1, seconds=4))
        for name, db, mood in (("up", 6.02, "building"), ("down", -6.02, "fading")):
            self.assertAlmostEqual(rows[name]["analysis"]["intensityChange"], db, delta=.1)
            self.assertIn(mood, rows[name]["moods"])

    def test_manual_overrides_keep_separate_measurements(self):
        row = self.tone("test", 110, lambda t: .025, energy=1, moods=["custom"], tags=["field"])
        track = self.analyze(row)["test"]
        for field in ("tags", "energy", "moods"):
            self.assertEqual(track[field], row[field])
        for field in ("energy", "moods"):
            self.assertEqual(track["sources"][field], "manual")
            self.assertNotEqual(track["analysis"][field], row[field])

    def test_manual_zero_and_multiword_labels_survive_suggestion(self):
        self.analyze(self.tone("manual", 3200, lambda t: .8, energy=0, moods=["low energy"]))
        self.cli("suggest", self.library, "--topic", "calm", "--energy", "0", "-o", "picks")
        first, = json.loads((self.root / "picks/music-suggestions.json").read_bytes())["matches"]
        self.assertEqual(first["score"], 100)
        self.assertEqual(first["energy"], 0)
        self.assertGreater(first["analysis"]["energy"], .5)
        self.assertEqual(first["sources"], dict(moods="manual", energy="manual"))

    def test_inconsistent_saved_estimate_is_stale(self):
        self.analyze(self.tone("test", 110, lambda t: .025))
        saved = json.loads(self.library.read_bytes())
        saved["tracks"][0]["energy"] = 1
        self.library.write_text(json.dumps(saved), encoding="utf-8")
        self.cli("suggest", self.library, "--topic", "test", "-o", "picks")
        picks = json.loads((self.root / "picks/music-suggestions.json").read_bytes())
        self.assertEqual(picks["matches"], [])
        self.assertEqual(len(picks["stale"]), 1)

    def test_unreliable_signals_get_no_moods(self):
        rows = self.analyze(self.tone("silent", 110, lambda t: 0),
                            self.tone("faint", 110, lambda t: .0001),
                            self.tone("brief", 2600, lambda t: .8, seconds=.5))
        for label in ("silent", "faint", "brief"):
            with self.subTest(label=label):
                self.assertEqual(rows[label]["moods"], [])
                self.assertEqual(rows[label]["analysis"]["moods"], [])
                self.assertTrue(rows[label]["analysis"]["warnings"])

    def test_missing_metadata_requires_opt_in_and_rights_stay_mandatory(self):
        row = self.tone("test", 200, lambda t: .1)
        self.manifest.write_text(json.dumps([row]), encoding="utf-8")
        self.cli("index", self.manifest, "-o", "index", reject=True)
        for value in (False, 1, "true"):
            with self.subTest(licensed=value):
                self.manifest.write_text(json.dumps([dict(row, licensed=value)]), encoding="utf-8")
                self.cli("index", self.manifest, "--analyze", "-o", "index", reject=True)


if __name__ == "__main__":
    unittest.main()
