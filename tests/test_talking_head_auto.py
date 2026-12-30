"""Exercise the talking-head CLI from a clean directory with synthetic media."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import read_srt, write_srt
from project import validate


class TalkingHeadAuto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="speech edit ")
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.primary = cls.root / "main recording.mp4"
        cls.other = cls.root / "second.mp4"
        cls.cutaway = cls.root / "coffee.mp4"
        for path, seconds in ((cls.primary, 14), (cls.other, 2), (cls.cutaway, 3)):
            cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=blue:s=128x96:r=25:d={seconds}"]
            if path == cls.primary:
                cmd += ["-f", "lavfi", "-i", f"anoisesrc=r=16000:d={seconds}:a=0.1:seed=28", "-c:a", "aac"]
            elif path == cls.other:
                cmd += ["-f", "lavfi", "-i", f"anullsrc=r=16000:d={seconds}", "-c:a", "aac"]
            subprocess.run([*cmd, "-threads", "1", "-c:v", "libx264", path], check=True)
        cls.lines = ["Sponsor announced a new partnership.", "Each morning starts with sunlight.",
                     "Place empty vessels beside me.", "Heat water until gently steaming.",
                     "Now pour coffee very slowly.", "Wait until bubbles have settled.",
                     "Enjoy every sip before work."]
        cls.srt = cls.primary.with_suffix(".srt")
        cls.words = cls.primary.with_suffix(".json")
        # Five words per two-second cue, on a 25 fps clock.
        write_srt([(i*50, (i+1)*50, line) for i, line in enumerate(cls.lines)], cls.srt, 25)
        cls.rows = [dict(start=i/2.5, end=(i+1)/2.5, text=text)
                    for i, text in enumerate(" ".join(cls.lines).split())]
        cls.words.write_text(json.dumps(cls.rows), encoding="utf-8")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.out = self.work / "new edit"

    def invoke(self, *args, brief="12 seconds, 25 fps", success=True):
        result = subprocess.run([sys.executable, "-B", S / "auto_edit.py", self.primary, *args,
                                 "--basic", "--no-render", "--brief", brief, "-o", self.out],
                                cwd=self.work, text=True, capture_output=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.out.exists())
        return result.stderr.rsplit("error:", 1)[-1]

    def test_insert_follows_spoken_word_after_an_exclusion(self):
        result = self.invoke("--talking-head", "--rapid-opening", "--srt", self.srt, "--words", self.words,
                             "--exclude", "sponsor", "--broll", self.cutaway)
        self.assertIsNone(result["export"])
        self.assertEqual(result["seconds"], 12)
        data = json.loads((self.out / "project.json").read_bytes())
        clips = validate(data, self.out)["clips"]
        report = json.loads((self.out / "review.json").read_bytes())["broll"]
        self.assertEqual((report["mode"], report["inserted"]), ("talking-head", 1))
        self.assertTrue(report["rapidOpening"])
        overlay, = [c for c in clips if c["kind"] == "video" and c["track"] == 1]
        self.assertEqual((overlay["path"], overlay["volume"]), (str(self.cutaway), 0))
        words = json.loads((self.out / "words.json").read_bytes())
        self.assertEqual([w["text"] for w in words], " ".join(self.lines[1:]).split())
        # The cue starts at 6s. The noun at 8.8s in the source is now spoken at 6.8s.
        coffee, = [w for w in words if w["text"] == "coffee"]
        self.assertAlmostEqual(coffee["start"], 6.8)
        self.assertAlmostEqual(overlay["at"], coffee["start"])
        cue, = [c for c in report["cues"] if c.get("clip") == overlay["id"]]
        self.assertAlmostEqual(cue["wordAt"], coffee["start"])
        self.assertEqual(cue["evidence"], "filename")
        captions = list(read_srt(self.out / "captions.srt", 25))
        self.assertEqual(captions[3], (150, 200, self.lines[4]))
        self.assertEqual(json.loads(self.words.read_bytes()), self.rows)

    def test_sidecars_follow_recordings_when_order_reverses(self):
        extra_srt = self.work / "other.srt"
        extra_words = self.work / "other.json"
        sentence = "An unexpected visitor arrives."
        write_srt([(0, 50, sentence)], extra_srt, 25)
        # A long measured pause inside the first selected caption must shift
        # the clock of the entire next recording, even with captions disabled.
        times = [(0, .2), (.2, .4), (1.6, 1.8), (1.8, 2)]
        segments = [dict(word=t, start=a, end=b) for t, (a, b) in zip(sentence.split(), times)]
        extra_words.write_text(json.dumps(dict(word_segments=segments)), encoding="utf-8")
        result = self.invoke(self.other, "--talking-head", "--intimate", "--srt", self.srt,
                             "--srt", extra_srt, "--words", self.words, "--words", extra_words,
                             brief="16 seconds, 25 fps, reverse order, no captions")
        self.assertFalse((self.out / "captions.srt").exists())
        words = json.loads((self.out / "words.json").read_bytes())
        self.assertEqual([w["text"] for w in words], (sentence + " " + " ".join(self.lines)).split())
        self.assertAlmostEqual(words[0]["start"], 0)
        self.assertLess(words[2]["start"], 1.6)
        self.assertAlmostEqual(words[3]["end"], words[4]["start"])
        self.assertLess(words[4]["start"], 2)
        self.assertAlmostEqual(words[-1]["end"], words[4]["start"] + 14)
        self.assertAlmostEqual(words[-1]["end"], result["seconds"])

    def test_options_require_explicit_mode(self):
        for flags in (["--words", self.words], ["--intimate"], ["--rapid-opening"], ["--trim-fillers"]):
            with self.subTest(flags=flags):
                error = self.invoke("--srt", self.srt, *flags, success=False)
                self.assertIn("--talking-head", error)

    def test_isolated_filler_removal_is_opt_in(self):
        source_srt = self.work / "pause.srt"
        source_words = self.work / "pause.json"
        write_srt([(0, 50, "Start um pouring.")], source_srt, 25)
        rows = [dict(start=0, end=.4, text="Start"), dict(start=.8, end=1.2, text="um"),
                dict(start=1.6, end=2, text="pouring.")]
        source_words.write_text(json.dumps(rows), encoding="utf-8")
        flags = ["--talking-head", "--srt", source_srt, "--words", source_words]
        original = self.invoke(*flags)
        baseline = json.loads((self.out / "words.json").read_bytes())
        self.assertEqual([w["text"] for w in baseline], ["Start", "um", "pouring."])
        self.out = self.work / "trimmed"
        trimmed = self.invoke(*flags, "--trim-fillers")
        self.assertLess(trimmed["seconds"], original["seconds"])
        words = json.loads((self.out / "words.json").read_bytes())
        self.assertEqual([w["text"] for w in words], ["Start", "pouring."])
        self.assertLess(words[-1]["start"], baseline[-1]["start"])
        captions = list(read_srt(self.out / "captions.srt", 25))
        self.assertEqual(" ".join(t for _, _, t in captions), "Start pouring.")
        review = json.loads((self.out / "review.json").read_bytes())
        self.assertEqual([row["text"] for row in review["cuts"]], ["Start", "pouring."])
        self.assertEqual([row["reason"] for row in review["trims"]], ["filler"])

    def test_words_alone_produce_offline_cues_and_protect_adjacent_hesitations(self):
        rows = [dict(start=i*.6, end=i*.6+.3, text=w)
                for i, w in enumerate(["Start", "um", "uh", "again."])]
        sidecar = self.work / "isolated.json"
        sidecar.write_text(json.dumps(rows), encoding="utf-8")
        self.invoke("--talking-head", "--words", sidecar, "--trim-fillers")
        words = json.loads((self.out / "words.json").read_bytes())
        self.assertEqual([w["text"] for w in words], ["Start", "um", "uh", "again."])
        self.assertTrue((self.out / "captions.srt").exists())

    def test_excluded_word_tail_does_not_reappear_at_rounded_boundary(self):
        srt = self.work / "border.srt"
        sidecar = self.work / "border.json"
        write_srt([(0, 1046, "Sponsor."), (1046, 2000, "Coffee.")], srt, 1000)
        rows = [dict(start=0, end=1.046, text="Sponsor."),
                dict(start=1.046, end=2, text="Coffee.")]
        sidecar.write_text(json.dumps(rows), encoding="utf-8")
        self.invoke("--talking-head", "--srt", srt, "--words", sidecar, "--exclude", "Sponsor")
        words = json.loads((self.out / "words.json").read_bytes())
        self.assertEqual([w["text"] for w in words], ["Coffee."])

    def test_missing_or_unrelated_timing_never_falls_back_to_cue_starts(self):
        unrelated = self.work / "unrelated.json"
        rows = [dict(w, text="tea") if w["text"] == "coffee" else w for w in self.rows]
        unrelated.write_text(json.dumps(rows), encoding="utf-8")
        for flags in ([], ["--words", "-"], ["--words", unrelated],
                      ["--words", self.words, "--words", self.words]):
            with self.subTest(flags=flags):
                self.invoke("--talking-head", "--srt", self.srt, *flags, success=False)
        self.invoke("--talking-head", "--no-speech", success=False)


if __name__ == "__main__":
    unittest.main()
