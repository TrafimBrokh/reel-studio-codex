"""Verify optional internal pause removal with synthetic audio and timed words."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import write_srt
from project import validate
from takes import protected_speech, silence_cuts


def word(start, end, text):
    return dict(start=start, end=end, text=text)


class QuietGapTests(unittest.TestCase):
    def test_only_quiet_bins_in_passage_and_no_missing_audio(self):
        levels = [(-80, 0)]*160
        levels[40:80] = [(-24, 0)]*40
        words = [word(0, .5, "Start"), word(3, 3.5, "end")]
        self.assertEqual(silence_cuts(None, 0, 4, words, 30, levels=levels),
                         [(18, 27), (63, 87)])
        self.assertEqual(silence_cuts(None, 0, 4, words, 60, levels=levels[:100]),
                         [(36, 54), (126, 144)])
        self.assertEqual(silence_cuts(None, 1, 4, words, 30, levels=levels), [])
        self.assertEqual(silence_cuts(None, 0, 4, words, 30, minimum=1.1, levels=levels), [])

    def test_protect_overlapping_and_zero_duration_tokens(self):
        words = [word(0, 1, "Soft"), word(.2, .4, "overlap"), word(1.5, 1.5, "a"),
                 word(2, 2.5, "last")]
        cuts = silence_cuts(None, 0, 3, words, 24, pad=0, levels=[(-80, 0)]*120)
        self.assertEqual(cuts, [(24, 36), (38, 48)])

    def test_word_alignment(self):
        groups = [[(0, 45, "Hello world.")]]
        self.assertEqual(protected_speech(groups, None), [[(0, 45)]])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"words.json"
            path.write_text(json.dumps([word(0, .99, "Hello"), word(.99, 1.5, "world")]))
            shared = [[(0, 30, "Hello"), (30, 45, "world")]]
            self.assertEqual(protected_speech(shared, path), [[(0, 30), (29, 45)]])
            for tail in [[word(1, 1.5, "unrelated")], [word(1, 2, "world")],
                         [word(1, 1, "world"), word(2, 3, "extra")], [word(True, 1.5, "world")]]:
                items = [word(0, .2, "Hello"), *tail]
                path.write_text(json.dumps(items))
                with self.subTest(items=items), self.assertRaises(ValueError):
                    protected_speech(groups, path)


class TightTakesTests(unittest.TestCase):
    def test_cli_retime_captions_and_review(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, srt, words = root/"sample.mov", root/"sample.srt", root/"words.json"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=128x96:d=4",
                            "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=4",
                            "-c:v", "libx264", "-c:a", "pcm_s16le", source], check=True)
            write_srt([(0, 90, "Look at this."), (90, 120, "Stay.")], srt)
            timings = [word(0, .5, "Look"), word(1.5, 1.8, "at"),
                       word(2.5, 3, "this."), word(3, 4, "Stay.")]
            words.write_text(json.dumps(timings))
            cmd = [sys.executable, "-B", S/"takes.py", source, srt, "--captions", "--visual", "off"]

            def run(name, *options):
                out = root/f"{name}.json"
                subprocess.run([*cmd, *options, "-o", out], check=True, capture_output=True)
                return json.loads(out.read_text())

            original = run("original")
            self.assertNotIn("takeSilence", original)
            self.assertEqual(run("cue-only", "--tight")["clips"], original["clips"])
            data = run("trimmed", "--tight", "--words", words)
            self.assertEqual(data["takeSilence"]["cuts"], 2)
            self.assertAlmostEqual(data["takeSilence"]["removedSeconds"], 35/30)
            self.assertEqual(data["takeReview"][0]["speechProtection"], "words")
            cuts = data["takeReview"][0]["silenceCuts"]
            self.assertEqual([(round(c["start"]*30), round(c["end"]*30)) for c in cuts],
                             [(19, 41), (58, 71)])
            clips = validate(data, root)["clips"]
            videos = [c for c in clips if c["kind"] == "video"]
            captions = [c for c in clips if c.get("caption")]
            self.assertEqual([round(c["at"]*30) for c in videos], [0, 19, 36, 55])
            self.assertEqual([round(c["offset"]*30) for c in videos], [0, 41, 71, 90])
            self.assertEqual([(c["text"], round(c["at"]*30), round(c["duration"]*30))
                              for c in captions], [("Look at this.", 0, 55), ("Stay.", 55, 30)])
            # Only the replacement has word timing. Choose it over the filler take.
            filler = root/"filler.srt"
            write_srt([(0, 90, "Um look at this."), (90, 120, "Stay.")], filler)
            cmd[4] = filler
            alternative = run("alternate", "--tight", "--alternate", source, srt,
                              "--alternate-words", words)
            self.assertTrue(alternative["takeReview"][0]["candidates"][1]["selected"])
            self.assertEqual([g["speechProtection"] for g in alternative["takeReview"]],
                             ["words", "cues"])
            self.assertEqual(alternative["clips"], data["clips"])
            for bad in [["--words", words], ["--tight", "--alternate-words", words],
                        ["--tight", "--min-silence", "nan"]]:
                out = root/"invalid.json"
                self.assertNotEqual(subprocess.run([*cmd, *bad, "-o", out], capture_output=True).returncode, 0)
                self.assertFalse(out.exists())
