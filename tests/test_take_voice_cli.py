"""Exercise delivery preferences end to end with synthetic voiced test signals."""
from array import array
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TAKES = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/takes.py"


def recording(folder):
    """Keep duration, six syllable envelopes and RMS fixed while varying pitch."""
    rate = 16000
    pcm = array("h", [0] * (rate // 10))
    for varying in (False, True):
        phase = 0.0
        samples = []
        for index in range(6 * 4800):
            syllable, pos = divmod(index, 4800)
            # A raised cosine rises from 110 to 195 Hz, then falls to 135 Hz.
            t = index / (3 * 4800)
            low = 110 if t < 1 else 135
            hz = low + (195 - low) * (1 - math.cos(math.pi * t)) / 2 if varying else 132
            phase += math.tau * hz / rate
            envelope = math.sin(math.pi * min(pos, 4000) / 4000)
            gain = (1, .84, .92, .78, .96, .88)[syllable]
            samples.append(gain * envelope * (math.sin(phase) + .25 * math.sin(2 * phase)))
        rms = math.sqrt(sum(x*x for x in samples) / len(samples))
        # For this fixed envelope a common 26.9% RMS gives a 70% peak.
        pcm.extend(round(32767 * .269 * x / rms) for x in samples)
        pcm.extend([0] * (3 * rate // 10))
    if sys.byteorder == "big":
        pcm.byteswap()
    video = folder / "same words.mov"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=160x96:r=30:d=4.3",
                    "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0",
                    "-c:v", "libx264", "-c:a", "pcm_s16le", video],
                   input=pcm.tobytes(), capture_output=True, check=True, timeout=30)
    srt = video.with_suffix(".srt")
    srt.write_text("1\n00:00:00,100 --> 00:00:01,900\nWatch the paper unfold.\n\n"
                   "2\n00:00:02,200 --> 00:00:04,000\nWatch the paper unfold.\n", encoding="utf-8")
    return video, srt


class TakeVoiceCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def test_delivery_changes_the_cut_and_records_evidence(self):
        video, srt = recording(self.work)

        def run(mode=None):
            out = self.work / f"{mode}.json"
            command = [sys.executable, "-B", TAKES, video, srt, "--visual", "off", "--pad", "0", "-o", out]
            if mode:
                command.extend(["--delivery", mode])
            result = subprocess.run(command, cwd=self.work, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(out.read_text(encoding="utf-8"))

        baseline = run()
        self.assertEqual(run("off"), baseline)
        self.assertNotIn("takeDeliveryMode", baseline)
        group, = baseline["takeReview"]
        self.assertNotIn("delivery", group)
        self.assertTrue(all("delivery" not in row for row in group["candidates"]))
        original = baseline["clips"][0]["offset"]
        for mode, winner, offset in [("calm", 0, .1), ("expressive", 1, 2.2)]:
            with self.subTest(mode=mode):
                project = run(mode)
                self.assertEqual(project["takeDeliveryMode"], mode)
                clip, = project["clips"]
                self.assertEqual(clip["offset"], offset)
                self.assertEqual(clip["duration"], 1.8)
                group, = project["takeReview"]
                decision = group["delivery"]
                self.assertEqual(decision["target"], mode)
                self.assertEqual(decision["status"], "ranked")
                self.assertEqual(decision["changed"], original != offset)
                self.assertTrue(decision["reason"])
                rows = group["candidates"]
                self.assertEqual([i for i, row in enumerate(rows) if row["selected"]], [winner])
                cues = [row["delivery"] for row in rows]
                self.assertAlmostEqual(cues[0]["pitchHz"], 132, delta=3)
                self.assertLess(cues[0]["pitchRangeSt"], 1)
                self.assertGreater(cues[1]["pitchRangeSt"], 5)
                self.assertGreater(cues[winner]["fit"], cues[1 - winner]["fit"])
                self.assertGreater(cues[winner]["adjustment"], cues[1 - winner]["adjustment"])
                for evidence in cues:
                    self.assertGreater(evidence["confidence"], 0)
                    self.assertLessEqual(evidence["confidence"], 1)
                    self.assertTrue(evidence["reason"])

    def test_unknown_delivery_fails_before_reading_media(self):
        out = self.work / "invalid.json"
        result = subprocess.run([sys.executable, "-B", TAKES, "unused.mov", "unused.srt",
                                 "--delivery", "unknown", "-o", out],
                                cwd=self.work, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--delivery", result.stderr)
        self.assertIn("invalid choice", result.stderr)
        self.assertFalse(out.exists())
