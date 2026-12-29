"""Offline B-roll placement with synthetic footage and deterministic CLIP vectors."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import broll
import semantic
from project import validate


class Broll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="broll test ")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name).resolve()
        cls.video = cls.root/"two shots.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=25:d=5",
                        "-threads", "1", "-c:v", "mpeg4", str(cls.video)], check=True)
        cls.voice = cls.root/"my voice.wav"
        with wave.open(str(cls.voice), "wb") as file:
            file.setparams((1, 2, 8000, 0, "NONE", ""))
            file.writeframes(bytes(2*8000*12))

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.project = folder/"base.json"
        self.library = folder/"footage"
        self.library.mkdir()
        self.out = folder/"my new edit"
        self.words = folder/"words.json"
        self.base = dict(version=2, fps=25, markers=[dict(at=1, label="A")],
                         trackSettings={"0": {"gain": .7}}, clips=[
            dict(id="broll-0", kind="audio", track=0, role="voice", at=0, duration=5,
                 offset=1, speed=2, volume=.8, custom="keep", path="../my voice.wav"),
            dict(id="subtitle", kind="text", track=1, at=0, duration=5, caption=True, text="Words")])
        self.project.write_text(json.dumps(self.base))
        shot = dict(id="one", path="../../two shots.mp4", start=0, end=2, labels=["coffee"])
        self.index = dict(version=1, scenes=[shot, dict(shot, id="two", start=2, end=5,
                                                      labels=["bicycle"])])
        (self.library/"index.json").write_text(json.dumps(self.index))

    def test_srt_spacing_bounds_paths_and_audio(self):
        srt = self.words.with_suffix(".srt")
        srt.write_text("1\n00:00:00,517 --> 00:00:01,000\nМой кофе\n\n"
                       "2\n00:00:01,300 --> 00:00:01,700\nMy bike\n\n"
                       "3\n00:00:03,000 --> 00:00:03,500\nCoffee\n\n"
                       "4\n00:00:04,400 --> 00:00:05,000\nВелосипед\n")
        report = broll.build(self.project, srt, self.library/"index.json", self.out,
                             gap=.6, seconds=1)
        self.assertEqual(report["mode"], "keywords")
        self.assertEqual(report["inserted"], 2)
        self.assertEqual(report["cues"][1]["skip"], "spacing")
        self.assertEqual(report["cues"][2]["skip"], "used or too short")
        self.assertEqual(json.loads((self.out/"matches.json").read_bytes()), report)
        raw = json.loads((self.out/"project.json").read_bytes())
        self.assertEqual(raw["clips"][-1], self.base["clips"][-1])
        self.assertEqual(raw["markers"], self.base["markers"])
        self.assertEqual(raw["trackSettings"], self.base["trackSettings"])
        self.assertEqual(raw["clips"][2], dict(self.base["clips"][0], path="../../my voice.wav"))
        first, second, voice, _ = validate(raw, self.out)["clips"]
        self.assertEqual((voice["role"], voice["volume"], voice["path"]), ("voice", .8, str(self.voice)))
        self.assertEqual((first["at"], first["duration"], first["offset"]), (.52, 1, .5))
        self.assertEqual(second["duration"], .6)
        for clip in (first, second):
            self.assertEqual((clip["volume"], clip["path"], clip["track"]), (0, str(self.video), 1))
        self.assertEqual(json.loads(self.project.read_bytes()), self.base)
        with self.assertRaises(FileExistsError):
            broll.build(self.project, srt, self.library, self.out)

    def test_source_words_semantics_and_score_gate(self):
        self.words.write_text(json.dumps([dict(start=.2, end=.6, text="Discard."),
                                          dict(start=2, end=2.3, text="Pedal"),
                                          dict(start=2.4, end=3, text="away!"),
                                          dict(start=8, end=9, text="Unrelated.")]))
        def vector(i):
            return semantic.pack([int(i == j) for j in range(512)])
        vectors = dict(one=dict(image=vector(0)), two=dict(image=vector(1)))
        (self.library/"clip.json").write_text(json.dumps(dict(revision=semantic.REVISION, vectors=vectors)))
        encoded = {"Pedal away!": vector(1), "Unrelated.": vector(2)}
        with patch.object(broll, "encode_queries", return_value=encoded) as spy:
            report = broll.build(self.project, self.words, self.library, self.out, source=self.voice, gap=0)
        spy.assert_called_once_with(list(encoded))
        first, second = report["cues"]
        self.assertEqual((report["mode"], first["at"], first["scene"]), ("clip", .52, "two"))
        self.assertEqual(first["evidence"]["wordOverlap"], 0)
        self.assertEqual(second["skip"], "no match")

    def test_occupied_video_and_fallback(self):
        self.base["clips"].append(dict(id="manual", kind="video", track=1, at=1,
                                       duration=1, offset=3, path="../two shots.mp4", volume=0))
        self.project.write_text(json.dumps(self.base))
        self.words.write_text(json.dumps([dict(start=0, end=.2, text="Coffee."),
                                          dict(start=1, end=2, text="Bike."),
                                          dict(start=4, end=5, text="Bike.")]))
        (self.library/"clip.json").write_text("{}")
        with patch.object(broll, "encode_queries", side_effect=ImportError("offline")):
            with self.assertRaises(ImportError):
                broll.build(self.project, self.words, self.library, self.out, mode="clip")
            report = broll.build(self.project, self.words, self.library, self.out, gap=0)
        self.assertIn("offline", report["warning"])
        first, second, third = report["cues"]
        self.assertEqual(first["duration"], 1)
        self.assertEqual(second["skip"], "no room")
        self.assertEqual(third["skip"], "used or too short")

    def test_invalid_or_dangerous_settings_write_nothing(self):
        self.words.write_text(json.dumps([dict(start=0, end=.2, text="Coffee")]))
        for settings in (dict(gap=-1), dict(seconds=float("nan")), dict(track=32), dict(mode="clip")):
            with self.assertRaises(ValueError):
                broll.build(self.project, self.words, self.library, self.out, **settings)
        self.base["trackSettings"]["2"] = {"solo": True}
        self.project.write_text(json.dumps(self.base))
        with self.assertRaisesRegex(ValueError, "solo"):
            broll.build(self.project, self.words, self.library, self.out, track=2)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
