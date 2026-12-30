"""Exercise retake evidence gates with synthetic PCM and no media files."""
from array import array
import math
from pathlib import Path
import random
import subprocess
import sys
import unittest
from unittest.mock import call, patch

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import take_voice
from takes import _take_similarity, words


RATE = 8000
FPS = 24


def candidate(index):
    text = "Fold the paper."
    return dict(path=Path(f"sample-{index}.mp4"), start=10, end=38,
                cues=[(12, 24, "Fold"), (24, 36, "the paper.")],
                text=text, words=["fold", "the", "paper"], quality=80-index,
                metrics={"clipFraction": 0., "voiceDb": -20.})


def noise(seed):
    rng = random.Random(seed)
    return array("h", (rng.randint(-8000, 8000) for _ in range(RATE)))


def sweep(width):
    """A one-second frequency sweep with a rising amplitude envelope."""
    pcm = array("h")
    for i in range(RATE):
        t = i / RATE
        phase = math.tau * (135*t + width*t*t/2)
        pcm.append(round((3500 + 4500*t) * math.sin(phase)))
    return pcm


class TakeVoiceEvidenceTests(unittest.TestCase):
    def test_delivery_cannot_substitute_signed_values_or_percentages(self):
        def passage(number):
            text = f"Here the value is {number} today."
            return {"text": text, "words": words(text)}
        for value in ("-2.7", "−2.7", "2.7%", "2.7 %", "£2.7", "2.7 €", "$2.7", "¥2.7"):
            self.assertEqual(_take_similarity(passage("2.7"), passage(value), "expressive"), 0)
        self.assertEqual(_take_similarity(passage("£27"), passage("$27"), "auto"), 0)
        self.assertEqual(_take_similarity(passage("−£27"), passage("£27"), "energetic"), 0)
        self.assertEqual(_take_similarity(passage("−2.7"), passage("-2.7"), "calm"), 1)

    def compare(self, *samples, target="auto", status="uncertain"):
        group = [candidate(i) for i in range(len(samples))]
        with patch.object(take_voice, "decode", side_effect=samples) as decode:
            summary = take_voice.rank(group, target, FPS)
        self.assertEqual(summary["status"], status)
        self.assertEqual(summary["target"], target)
        self.assertTrue(summary["reason"])
        # Decode only spoken cues, including the second cue but excluding handles.
        expected = [] if status == "single" else [call(c["path"], .5, 1.5) for c in group]
        self.assertEqual(decode.call_args_list, expected)
        rows = [c["metrics"]["delivery"] for c in group]
        for i, row in enumerate(rows):
            self.assertEqual(group[i]["quality"], 80-i)
            self.assertTrue(row["reason"])
            self.assertTrue(0 <= row["confidence"] <= 1)
            self.assertTrue(0 <= row["adjustment"] <= 8)
            if status != "ranked":
                self.assertEqual(row["adjustment"], 0)
        return rows

    def test_single_skips_decoder(self):
        row, = self.compare(None, status="single")
        self.assertIsNone(row["fit"])
        self.assertEqual(row["confidence"], 0)

    def test_off_skips_decoding_and_adds_no_evidence(self):
        group = [candidate(0), candidate(1)]
        with patch.object(take_voice, "decode") as decode:
            self.assertEqual(take_voice.rank(group, "off", FPS)["status"], "off")
        decode.assert_not_called()
        self.assertTrue(all("delivery" not in item["metrics"] for item in group))

    def test_pulsed_steady_tone_is_not_voiced_contrast(self):
        def pulse(width):
            return array("h", (round(8000 * math.sin(math.tau*180*i/RATE)) if i % 4000 < width else 0
                               for i in range(RATE)))
        for row in self.compare(pulse(3000), pulse(1500), target="expressive"):
            self.assertEqual(row["confidence"], 0.)

    def test_empty_and_truncated_samples(self):
        for length in (0, RATE // 2):
            with self.subTest(samples=length):
                rows = self.compare(sweep(80)[:length], array("h"))
                self.assertEqual([r["confidence"] for r in rows], [0, 0])

    def test_short_cue_never_decoded(self):
        group = [candidate(0), candidate(1)]
        for c in group:
            c.update(cues=[(12, 18, c["text"])], end=20)
        with patch.object(take_voice, "decode") as decode:
            summary = take_voice.rank(group, "calm", FPS)
        decode.assert_not_called()
        self.assertEqual(summary["status"], "uncertain")
        for c in group:
            self.assertEqual(c["metrics"]["delivery"]["adjustment"], 0)

    def test_silence_is_not_evidence_for_calm(self):
        silent = array("h", [0]) * RATE
        for row in self.compare(silent, silent, target="calm"):
            self.assertEqual(row["voicedFraction"], 0)
            self.assertEqual(row["pauseFraction"], 1)
            self.assertEqual(row["confidence"], 0)

    def test_independent_noise_is_not_evidence_for_energy(self):
        for row in self.compare(noise(23), noise(91), target="energetic"):
            self.assertEqual(row["confidence"], 0)
            self.assertIsNone(row["fit"])

    def test_bad_third_take_disables_otherwise_distinct_ranking(self):
        pair = sweep(8), sweep(105)
        first, second = self.compare(*pair, target="expressive", status="ranked")
        self.assertGreater(second["fit"], first["fit"])
        self.assertGreater(second["adjustment"], first["adjustment"])
        rows = self.compare(*pair, noise(17), target="expressive")
        self.assertEqual([r["confidence"] for r in rows], [first["confidence"], second["confidence"], 0])
        self.assertTrue(all(r["fit"] is None for r in rows))

    def test_invalid_or_missing_source_falls_back_without_exposing_path(self):
        for error in (ValueError, FileNotFoundError, subprocess.SubprocessError):
            with self.subTest(error=error):
                bad, good = self.compare(error("invalid/private-path"), sweep(75))
                self.assertNotIn("private-path", bad["reason"])
                self.assertEqual(bad["confidence"], 0)
                self.assertGreater(good["confidence"], 0)


if __name__ == "__main__":
    unittest.main()
