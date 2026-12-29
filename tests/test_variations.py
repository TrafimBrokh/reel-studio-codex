import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from project import validate
from variations import automatic, build, build_auto


class Variations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root / "Source edit.json"
        self.out = self.root / "alternate edits"
        Image.new("RGB", (64, 64), "blue").save(self.root / "sample frame.png")
        self.base = dict(version=2, custom="retained", clips=[
            dict(id="hook-1", kind="image", path="sample frame.png", track=0, at=0, duration=3),
            dict(id="label", kind="text", track=1, text="Labels", at=1, duration=.4)])
        self.src.write_text(json.dumps(self.base))

    def test_combinations_and_no_title_overlap(self):
        result = json.loads(subprocess.check_output([
            sys.executable, "-B", str(S/"variations.py"), str(self.src),
            "--hook", "One", "--hook", "Два", "--ending", "End", "--ending", "Done",
            "--out", str(self.out)]))
        self.assertEqual(len(result), 4)
        self.assertEqual(result, json.loads((self.out/"manifest.json").read_bytes()))
        for variant in result:
            data = json.loads((self.out/variant["project"]).read_bytes())
            validate(data, self.out)
            hook, ending = data["clips"][-2:]
            self.assertEqual(hook["duration"], 1.5)
            self.assertEqual(hook["duration"], ending["at"])
            self.assertEqual(data["custom"], "retained")
            self.assertFalse(Path(data["clips"][0]["path"]).is_absolute())
            self.assertEqual(variant["seconds"], 3)
        self.assertEqual(json.loads(self.src.read_bytes()), self.base)
        with self.assertRaises(FileExistsError):
            build(self.src, [{"name":"New"}], self.out)

    def test_inserts_and_replacements(self):
        manifest = build(self.src, [
            dict(name="Original"),
            dict(name="B", intro="sample frame.png", outro="sample frame.png",
                 replace={"label": "Try this"}),
            dict(name="C", remove=["label"])], self.out, seconds=.5)
        self.assertEqual([row["seconds"] for row in manifest], [3, 4, 3])
        b = json.loads((self.out/"02.json").read_bytes())
        validate(b, self.out)
        self.assertEqual([clip["at"] for clip in b["clips"]], [.5, 1.5, 0, 3.5])
        self.assertEqual(b["clips"][1]["text"], "Try this")
        self.assertEqual(len(json.loads((self.out/"03.json").read_bytes())["clips"]), 1)

    def test_bad_variation_is_atomic(self):
        for spec in (dict(name="B", replace={"absent": "Oops"}), dict(name="A"),
                     dict(name="B", remove=["invalid"]), dict(name="B", hokk="typo")):
            with self.assertRaises(ValueError):
                build(self.src, [dict(name="A"), spec], self.out)
            self.assertFalse(self.out.exists())

    def test_auto_twenty_editorial_choices_and_repeatability(self):
        shots = [dict(self.base["clips"][0], id=f"shot-{i}", at=i*2, duration=2)
                 for i in range(6)]
        self.base.update(clips=shots, fps=25)
        self.src.write_text(json.dumps(self.base))
        manifest = json.loads(subprocess.check_output([
            sys.executable, "-B", str(S/"variations.py"), str(self.src),
            "--auto", "20", "--seed", "13", "--out", str(self.out)]))
        self.assertEqual(len(manifest), 20)
        self.assertEqual(manifest, json.loads((self.out/"manifest.json").read_bytes()))
        edits = [json.loads((self.out/r["project"]).read_bytes()) for r in manifest]
        for edit in edits:
            validate(edit, self.out)
            self.assertEqual(edit["custom"], "retained")
            self.assertEqual(edit["fps"], 25)
            for clip in edit["clips"]:
                self.assertEqual((self.out/clip["path"]).resolve(), self.root/"sample frame.png")
        self.assertEqual(len({(p["width"], p["height"], p["clips"][0]["effect"])
                              for p in edits}), 20)
        self.assertGreaterEqual(len({tuple(c["id"] for c in p["clips"]) for p in edits}), 5)
        self.assertGreaterEqual(len({row["seconds"] for row in manifest}), 10)
        self.assertEqual(json.loads(self.src.read_bytes()), self.base)
        first = automatic(self.base, seed=13)
        self.assertEqual(first[:4], automatic(self.base, 4, seed=13))
        self.assertNotEqual(first, automatic(self.base, seed=12))
        self.assertEqual([p["name"] for p in first], [p["name"] for p in edits])
        with self.assertRaises(FileExistsError):
            build_auto(self.src, self.out)

    def test_auto_remaps_layers_cues_keyframes_and_markers(self):
        with wave.open(str(self.root/"test audio.wav"), "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(bytes(9 * 8000 * 2))
        shots = [dict(self.base["clips"][0], id=f"shot-{i}", at=i*2, duration=2)
                 for i in range(3)]
        shots.extend([
            dict(id="voice", kind="audio", role="voice", track=1, at=0, duration=6,
                 offset=.5, speed=1.25, path="test audio.wav", fadeIn=.2, fadeOut=.6),
            dict(id="title", kind="text", track=2, at=0, duration=6, text="Overlay",
                 x=.2, keyframes=[{"t": 6, "x": .8}]),
            dict(id="voice-2", kind="text", track=2, at=3.5, duration=1,
                 caption=True, text="Do not split"),
            dict(id="tail", kind="text", track=3, at=5, duration=.5,
                 caption=True, text="Tail")])
        self.base.update(clips=shots, fps=24, markers=[dict(at=5, label="Tail")],
                         trackSettings={"1": {"gain": .8}})
        self.src.write_text(json.dumps(self.base))
        build_auto(self.src, self.out, count=5)
        edit = json.loads((self.out/"02.json").read_bytes())
        validate(edit, self.out)
        audio = [c for c in edit["clips"] if c["kind"] == "audio"]
        self.assertEqual(len(audio), 2)
        self.assertEqual(edit["trackSettings"], self.base["trackSettings"])
        # Moving the last section before the first snaps the cut past the cue.
        self.assertEqual(audio[0]["offset"], .5 + 4.5*1.25)
        self.assertAlmostEqual(audio[0]["speed"]*audio[0]["duration"], 1.5*1.25)
        self.assertEqual(audio[0]["at"], 0)
        self.assertEqual(audio[0]["fadeIn"], 0)
        self.assertEqual(audio[1]["at"], audio[0]["duration"])
        self.assertEqual(audio[1]["offset"], .5)
        self.assertEqual(audio[1]["fadeOut"], 0)
        self.assertEqual(audio[1]["id"], "voice-3")
        cues = [c for c in edit["clips"] if c.get("caption")]
        self.assertEqual([c["text"] for c in cues], ["Tail", "Do not split"])
        self.assertEqual(cues[0]["at"], edit["markers"][0]["at"])
        self.assertAlmostEqual(cues[0]["at"] * audio[0]["speed"], .5*1.25, delta=1/24)
        overlay = next(c for c in edit["clips"] if c["id"] == "title")
        self.assertAlmostEqual(overlay["keyframes"][0]["x"], .65)
        self.assertEqual(overlay["keyframes"][-1]["t"], audio[0]["duration"])

    def test_auto_single_take_speed_limits_and_fresh_output(self):
        # The in-memory API takes prevalidated data and never reads media.
        take = dict(id="a", kind="video", path="test.mp4", at=0, offset=1.5, duration=9,
                    speed=4, track=0, effect="blur")
        source = dict(version=2, fps=60, clips=[take])
        edits = automatic(source)
        self.assertTrue(any(len(e["clips"]) > 1 for e in edits))
        self.assertGreater(len({e["clips"][0]["offset"] for e in edits}), 1)
        for edit in edits:
            for clip in edit["clips"]:
                self.assertEqual(clip["effect"], "blur")
                self.assertLessEqual(clip["speed"], 4)
                self.assertLessEqual(clip["offset"] + clip["speed"] * clip["duration"], 37.5001)
        for bad in (-1, 0, True, 21, 1.5):
            with self.assertRaises(ValueError):
                build_auto(self.src, self.out, count=bad)
            self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            automatic(dict(self.base, clips=self.base["clips"][1:]))

    def test_auto_volume_only_keys_survive_reordering_and_retiming(self):
        with wave.open(str(self.root/"gain test.wav"), "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(bytes(6 * 8000 * 2))
        shots = [dict(self.base["clips"][0], id=f"shot-{i}", at=i*2, duration=2)
                 for i in range(3)]
        shots.append(dict(id="voice", kind="audio", track=1, at=0, duration=6, volume=0,
                          path="gain test.wav", keyframes=[dict(t=3, volume=1.5)]))
        self.src.write_text(json.dumps(dict(self.base, clips=shots, fps=25)))
        build_auto(self.src, self.out, count=2)
        edit = validate(json.loads((self.out/"02.json").read_bytes()), self.out)
        tail, head = [c for c in edit["clips"] if c["kind"] == "audio"]
        self.assertEqual(tail["offset"], 4)
        self.assertEqual(tail["keyframes"], [dict(t=0, volume=1.5), dict(t=tail["duration"], volume=1.5)])
        self.assertEqual([k["volume"] for k in head["keyframes"]], [0, 1.5, 1.5])
        self.assertAlmostEqual(head["keyframes"][1]["t"], .75 * head["duration"])
        self.assertEqual(head["keyframes"][-1]["t"], head["duration"])

    def test_auto_interpolates_volume_alongside_visual_keys(self):
        take = dict(id="a", kind="video", path="test.mp4", at=0, duration=6, track=0,
                    volume=.3, keyframes=[dict(t=6, volume=0, x=.8), dict(t=0, volume=1.5)])
        first = automatic(dict(version=2, fps=25, clips=[take]), count=1)[0]
        self.assertEqual(len(first["clips"]), 3)
        for i, clip in enumerate(first["clips"]):
            start, end = clip["keyframes"]
            self.assertAlmostEqual(start["volume"], 1.5 - i * .5)
            self.assertAlmostEqual(end["volume"], 1 - i * .5)
            self.assertAlmostEqual(start["x"], .5 + i * .1)
            self.assertAlmostEqual(end["x"], .6 + i * .1)
            self.assertEqual(end["t"], clip["duration"])

    def test_auto_leading_gap_and_cut_solo_track(self):
        image = self.base["clips"][0]
        with_gap = dict(self.base, clips=[dict(image, at=3, duration=1)])
        for edit in automatic(with_gap):
            self.assertTrue(edit["clips"])
            validate(edit, self.root)
        shots = [dict(image, id=f"shot-{i}", at=i, duration=1) for i in range(3)]
        shots.append(dict(image, id="solo", at=1, duration=1, track=1))
        project = dict(self.base, clips=shots, trackSettings={"1": {"solo": True}})
        bookends = automatic(project, count=5)[-1]
        self.assertEqual([c["id"] for c in bookends["clips"]], ["shot-0", "shot-2"])
        self.assertTrue(bookends["trackSettings"]["0"]["mute"])
        self.assertNotIn("0", project["trackSettings"])
