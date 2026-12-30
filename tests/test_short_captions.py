"""Offline CLI checks for editorial overlays and verbatim subtitles."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import read_srt
from project import validate


class ShortCaptions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="short captions ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.out = self.root / "new edit"
        Image.new("RGB", (360, 640), "blue").save(self.root / "backdrop.png")
        background = dict(id="bg", kind="image", path="backdrop.png", track=0, at=0, duration=8)
        self.project = dict(version=2, width=360, height=640, fps=25, clips=[background])
        self.words = [dict(text=text, start=(50*i+10*j+5)/25, end=(50*i+10*j+15)/25)
                      for i, phrase in enumerate(["Смотри сюда.", "This card.", "Still here.", "Last line."])
                      for j, text in enumerate(phrase.split())]
        self.payoff = dict(start=6, end=7.6, text="Take one step", reviewed=True)
        self.save("scene.json", self.project)
        self.save("words.json", self.words)
        self.save("payoff.json", self.payoff)

    def save(self, name, data):
        (self.root / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def run_cli(self, *args, fail=False):
        result = subprocess.run(
            [sys.executable, "-B", str(S / "short_captions.py"), "scene.json", "words.json",
             "--out", self.out.name, *args], cwd=self.root, text=True, capture_output=True, timeout=30)
        self.assertNotIn("Traceback", result.stderr)
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads((self.out / "project.json").read_text(encoding="utf-8"))

    def test_editorial_layers_preserve_speech_and_move_or_hide_whole_groups(self):
        # A partial card overlap must also affect the first word of the cue.
        self.save("cards.json", [dict(start=2.8, end=3.4), dict(start=4.8, end=5.4, y=.20)])
        data = self.run_cli("--hook", "Look here", "--face-top", "0.32", "--hook-duration", "1.6",
                            "--cards", "cards.json", "--payoff", "payoff.json")
        clips = {c["id"]: c for c in validate(data, self.out)["clips"]}
        self.assertEqual(Path(clips["bg"]["path"]), self.root / "backdrop.png")
        hook, payoff = clips["short-hook"], clips["short-payoff"]
        self.assertEqual((hook["kind"], hook["text"], hook["at"], hook["duration"]),
                         ("text", "Look here", 0, 1.6))
        self.assertTrue(0 < hook["y"] < .32)
        self.assertEqual((payoff["kind"], payoff["text"], payoff["at"], payoff["duration"]),
                         ("text", self.payoff["text"], 6, 1.6))

        cues = list(read_srt(self.out / "captions.srt", fps=25))
        self.assertEqual(cues, [(5, 25, "Смотри сюда."), (55, 75, "This card."),
                                (105, 125, "Still here."), (155, 175, "Last line.")])
        audit = json.loads((self.out / "short-captions.json").read_text(encoding="utf-8"))
        groups = audit["groups"]
        self.assertEqual([g["display"] for g in groups], ["caption", "card", "raised", "payoff"])
        self.assertEqual([(round(g["start"]*25), round(g["end"]*25), g["text"]) for g in groups], cues)

        visible, raised = set(), set()
        for clip in data["clips"]:
            if clip.get("karaoke"):
                self.assertEqual(clip["kind"], "image")
                with Image.open(self.out / clip["path"]) as plate:
                    self.assertIsNotNone(plate.getbbox())
                frames = range(round(clip["at"]*25), round((clip["at"]+clip["duration"])*25))
                visible.update(frames)
                if clip["y"] == .20:
                    raised.update(frames)
        self.assertEqual(visible, set(range(5, 25)) | set(range(105, 125)))
        self.assertEqual(raised, set(range(105, 125)))
        for name in ("words.json", "style.json"):
            self.assertTrue(json.loads((self.out / name).read_text(encoding="utf-8")))
        self.assertEqual(json.loads((self.root / "words.json").read_text(encoding="utf-8")), self.words)

    def test_phrase_balancing_and_speaker_breaks_reach_the_srt(self):
        words = [dict(text=t, start=i*.4, end=(i+1)*.4, speaker=1 if i < 4 else 2)
                 for i, t in enumerate("one two three four five six seven eight".split())]
        words[7]["breakBefore"] = True
        self.save("words.json", words)
        self.run_cli()
        self.assertEqual(list(read_srt(self.out / "captions.srt", fps=25)), [
            (0, 20, "one two"), (20, 40, "three four"), (40, 70, "five six seven"), (70, 80, "eight")])

    def test_long_phrase_stays_on_one_line_with_timed_emphasis_above_broll(self):
        self.project["clips"].append(dict(self.project["clips"][0], id="broll-1", track=4))
        self.project["trackSettings"] = {"5": {"hidden": True}}
        self.save("scene.json", self.project)
        self.save("words.json", [dict(text=t, start=i*.4, end=i*.4+.24, accent=i==0)
                                 for i, t in enumerate("Extraordinary mountain scenery".split())])
        data = self.run_cli()
        layers = [c for c in data["clips"] if c.get("karaoke")]
        self.assertEqual(len(layers), 3)
        self.assertEqual({c["track"] for c in layers}, {6})
        self.assertEqual([round(c["at"] * 25) for c in layers], [0, 10, 20])
        audit = json.loads((self.out / "short-captions.json").read_text(encoding="utf-8"))
        group, = audit["groups"]
        self.assertEqual(group["emphasis"][0]["method"], "manual")
        self.assertEqual(group["emphasis"][0]["end"], .4)
        for layer in layers:
            with Image.open(self.out / layer["path"]) as plate:
                self.assertLess(plate.height, 2 * group["fontSize"])
                self.assertGreater(plate.getbbox()[0], 24)

    def test_shared_frame_preserves_all_words_without_fabricated_timing(self):
        self.save("words.json", [dict(text="No", start=.2, end=.2),
                                 dict(text="cuts.", start=.201, end=.4)])
        data = self.run_cli()
        self.assertEqual(list(read_srt(self.out / "captions.srt", fps=25)), [(5, 10, "No cuts.")])
        self.assertEqual(len([c for c in data["clips"] if c.get("karaoke")]), 1)

    def test_source_words_follow_audible_cut_and_speed(self):
        with wave.open(str(self.root / "speech.wav"), "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(b"\x00\x10"*32000)
        clip = dict(id="voice", kind="audio", path="speech.wav", track=1, at=1,
                    offset=1, duration=1, speed=2)
        self.project["clips"].extend([clip, dict(clip, id="silent", at=4, volume=0)])
        self.save("scene.json", self.project)
        self.save("words.json", [dict(start=0, end=.5, text="before"),
                                 dict(start=1.4, end=2.2, text="kept"),
                                 dict(start=3, end=3.4, text="after")])
        self.run_cli("--source", "speech.wav")
        self.assertEqual(list(read_srt(self.out / "captions.srt", fps=25)), [(30, 40, "kept")])

    def test_conflicts_and_unreviewed_payoffs_leave_no_output(self):
        for review in (False, "true", 1):
            with self.subTest(review=review):
                self.save("payoff.json", dict(self.payoff, reviewed=review))
                self.run_cli("--payoff", "payoff.json", fail=True)
                self.assertFalse(self.out.exists())
        (self.root / "payoff.json").write_text(
            '{"start":6,"end":7,"text":"Conflict","reviewed":false,"reviewed":true}', encoding="utf-8")
        self.run_cli("--payoff", "payoff.json", fail=True)
        self.assertFalse(self.out.exists())
        self.save("payoff.json", self.payoff)
        for start, option in [(1, ("--hook", "Look here")), (6, ("--payoff", "payoff.json"))]:
            with self.subTest(option=option):
                self.save("cards.json", [dict(start=start, end=start+.8)])
                self.run_cli("--cards", "cards.json", *option, fail=True)
                self.assertFalse(self.out.exists())

    def test_replacement_is_explicit_and_never_overwrites(self):
        title = dict(id="title", kind="text", text="Keep", at=1, duration=1, track=1)
        self.project["clips"].extend([title, dict(title, id="old", text="Old", track=2, caption=True)])
        self.save("scene.json", self.project)
        self.run_cli(fail=True)
        self.assertFalse(self.out.exists())
        result = self.run_cli("--replace-captions")
        ids = {c["id"] for c in result["clips"]}
        self.assertIn("title", ids)
        self.assertNotIn("old", ids)
        self.run_cli("--replace-captions", "--hook", "New", fail=True)
        self.assertEqual(json.loads((self.out / "project.json").read_text(encoding="utf-8")), result)
        self.assertEqual(json.loads((self.root / "scene.json").read_text(encoding="utf-8")), self.project)


if __name__ == "__main__":
    unittest.main()
