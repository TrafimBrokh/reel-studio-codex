"""Speaker-aware subtitles from synthetic, alternating voiced sounds."""
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"


class SpeakerCaptions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root/"two voices.wav"
        with wave.open(str(self.source), "wb") as file:
            file.setparams((1, 2, 8000, 0, "NONE", ""))
            # Different pitch, harmonics and levels for alternating vocalizations.
            for f, energy, third in [(115, 5000, .45), (116, 2000, .48),
                                     (205, 9000, .12), (112, 3400, .50), (0, 0, 0)]:
                data = []
                for i in range(4000):
                    t = 2*math.pi*f*i/8000
                    data.append(int(energy*(math.sin(t)+third*math.sin(3*t))))
                file.writeframes(struct.pack("<4000h", *data))

    def run_cli(self, transcript, directory, *args, fail=False):
        result = subprocess.run([sys.executable, "-B", str(S/"speakers.py"), str(self.source),
                                 transcript, "--out", directory, *args], cwd=self.root,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, not fail, result.stderr)
        return self.root/directory

    def test_words_tracks_and_corrections(self):
        words = [dict(start=i/2, end=(i+1)/2, text=w)
                 for i, w in enumerate(["Добрый", "день.", "Здравствуйте!", "Вопрос?"])]
        words.append(dict(start=2., end=2., text="…"))
        (self.root/"words.json").write_text(json.dumps(words))
        out = self.run_cli("words.json", "first draft", "--speakers", "2")
        rows = json.loads((out/"speakers.json").read_text())
        self.assertEqual([x["speaker"] for x in rows], [1, 1, 2, 1])
        self.assertIn("Добрый день.", (out/"speaker-1.srt").read_text())
        self.assertIn("Здравствуйте!", (out/"speaker-2.srt").read_text())
        self.assertIn("Вопрос? …", (out/"captions.srt").read_text())
        project = json.loads((out/"project.json").read_text())
        source, *text = project["clips"]
        self.assertTrue((out/source["path"]).samefile(self.source))
        self.assertEqual([item["track"] for item in text], [1, 2, 1])
        self.assertNotEqual(text[0]["color"], text[1]["color"])
        self.run_cli("words.json", "first draft", fail=True)
        rows[0]["speaker"] = 2
        (self.root/"fixed.json").write_text(json.dumps(rows))
        fixed = self.run_cli("fixed.json", "fixed", "--use-labels")
        self.assertIn("Добрый", (fixed/"speaker-2.srt").read_text())

    def test_srt_inference_and_silence(self):
        clip = "2\n00:00:02,000 --> 00:00:02,500\nSoft\n"
        srt = self.root/"trial.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:00,500\nTest\n\n"+clip)
        out = self.run_cli("trial.srt", "trial")
        rows = json.loads((out/"speakers.json").read_text())
        self.assertTrue(rows[1]["inferred"])
        self.assertEqual(rows[1]["speaker"], 1)
        srt.write_text(clip)
        self.run_cli("trial.srt", "silence", fail=True)
        self.assertFalse((self.root/"silence").exists())

    def test_reject_overlaps_and_wrong_duration(self):
        for end in (1.2, 4):
            rows = [{"start": 0, "end": end, "text": "a"}, {"start": 1, "end": 2, "text": "b"}]
            (self.root/"words.json").write_text(json.dumps(rows))
            self.run_cli("words.json", "invalid", fail=True)
            self.assertFalse((self.root/"invalid").exists())


if __name__ == "__main__":
    unittest.main()
