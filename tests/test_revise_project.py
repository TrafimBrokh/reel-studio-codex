"""Offline batch revisions use generated test footage and no server."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import director
import project
import revise_project as revision
import variations


class Revisions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "two edits"
        self.root.mkdir()
        self.source = self.root / "source clip.png"
        self.extra = self.root / "second image.png"
        self.ref = self.root / "gray example.png"
        for path, color in [(self.source, "blue"), (self.extra, "red"), (self.ref, "gray")]:
            Image.new("RGB", (96, 64), color).save(path)
        self.files = {self.source, self.extra, self.ref}
        self.base = dict(version=2, fps=25, custom="intact", width=128, height=128,
                         markers=[dict(at=.8, label="A"), dict(at=1.5, label="B")],
                         trackSettings={"0": {"name": "Footage"}},
                         clips=[dict(id="shot-1", kind="image", path=str(self.source), track=0,
                                     at=0, duration=2, x=.1, keyframes=[dict(t=2, x=.9)], custom=12),
                                dict(id="title", kind="text", track=1, at=0, text="Intro",
                                     duration=.8, color="#BEEEEE"),
                                dict(id="caption-1", kind="text", track=2, at=.5, duration=.8,
                                     caption=True, text="One two")])

    def edit(self, instruction, **kwargs):
        return revision.revise(self.base, instruction, allowed_sources=self.files, **kwargs)

    def test_selected_copies_and_literal_commands(self):
        source = copy.deepcopy(self.base)
        projects = {"B": self.base, "A": self.base, "C": self.base}
        results = revision.revise_many(projects, ["C", "A"],
                                       'Замени заголовок на «Mute; trim to 1s!»; '
                                       'replace "two" with "three"\nсделай теплее',
                                       allowed_sources=self.files)
        self.assertEqual(list(results), ["C", "A"])
        for result in results.values():
            shot, title, caption = result["clips"]
            self.assertEqual(title["text"], "Mute; trim to 1s!")
            self.assertEqual(title["color"], "#BEEEEE")
            self.assertEqual(shot["effect"], "warm")
            self.assertEqual(shot["custom"], 12)
            self.assertEqual(shot["duration"], 2)
            self.assertEqual(caption["text"], "One three")
            self.assertEqual(result["trackSettings"], self.base["trackSettings"])
        results["A"]["clips"][0]["keyframes"].clear()
        self.assertTrue(results["C"]["clips"][0]["keyframes"])
        self.assertEqual(self.base, source)
        for selection in ("A", ["A", "A"], ["A", "missing"], [], ["C"]*21):
            with self.assertRaises(ValueError):
                revision.revise_many(projects, selection, "mute", allowed_sources=self.files)

    def test_trim_interpolates_and_snaps_marks(self):
        result = self.edit("Сократи до 1,01 сек; убери субтитры")
        self.assertEqual(result["fps"], 25)
        self.assertEqual(result["markers"], [self.base["markers"][0]])
        self.assertEqual(len(result["clips"]), 2)
        shot = result["clips"][0]
        self.assertEqual(shot["duration"], 1)
        self.assertAlmostEqual(shot["keyframes"][-1]["x"], .5)
        self.assertEqual(result["custom"], "intact")
        self.assertEqual(self.base["clips"][0]["duration"], 2)
        with self.assertRaises(ValueError):
            self.edit("trim to 3s")

    def test_title_and_cta_follow_recut_fragments(self):
        base = director.plan('6 seconds, title "Opening", CTA "Closing"', [self.source], model="")
        for index, variant in enumerate(variations.automatic(base, count=2)):
            titles = {c["id"] for c in variant["clips"] if c["kind"] == "text"}
            self.assertTrue({"title", "cta", "cta-2"} <= titles)
            if index == 0:
                self.assertIn("title-2", titles)
            revised = revision.revise(variant, 'заголовок «Сначала»; CTA "New ending"',
                                      allowed_sources=self.files)
            self.assertEqual(len(revised["clips"]), len(variant["clips"]))
            for old, new in zip(variant["clips"], revised["clips"]):
                if old["id"] in titles:
                    replacement = "Сначала" if old["text"] == "Opening" else "New ending"
                    self.assertEqual(new, dict(old, text=replacement))

    def test_revise_manual_variant_titles_in_place(self):
        base = director.plan("1 second", [self.source], model="")
        spec = dict(name="A", hook="First", ending="Last")
        variant = variations._variation(base, spec, self.root, 2)
        revised = revision.revise(variant, 'hook "Next"; финал «Конец»', allowed_sources=self.files)
        picture, hook, ending = variant["clips"]
        self.assertEqual(revised["clips"], [picture, dict(hook, text="Next"), dict(ending, text="Конец")])
        revised = revision.revise(variant, 'title "Next"; CTA "End"', allowed_sources=self.files)
        self.assertEqual(revised["clips"], [picture, dict(hook, text="Next"), dict(ending, text="End")])

    def test_distinct_titles_and_captions_are_preserved(self):
        self.base["fps"] = 30  # All fixture boundaries land on whole frames here.
        title = self.base["clips"][1]
        self.base["clips"].extend([dict(title, id="title-1"), dict(title, id="title-2", text="Other"),
                                   dict(title, id="title-3", track=4), dict(title, id="title-4", caption=True)])
        variant = variations._variation(self.base, dict(name="B", hook="First"), self.root, 2)
        revised = revision.revise(variant, 'title "Base"; хук «Хук»', allowed_sources=self.files)
        expected = copy.deepcopy(variant["clips"])
        expected[1]["text"] = "Base"
        expected[-1]["text"] = "Хук"
        self.assertEqual(revised["clips"], expected)

    def test_append_mix_and_replace(self):
        audio = self.root / "tone.wav"
        with wave.open(str(audio), "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(bytes(8000*2))
        self.files.add(audio)
        result = self.edit('append media; CTA "End"; volume 30%', media=[self.extra, audio])
        shot, sound, text = result["clips"][-3:]
        self.assertEqual((shot["at"], shot["duration"]), (2, 3))
        self.assertEqual((sound["at"], sound["volume"]), (0, .3))
        self.assertAlmostEqual(text["at"] + text["duration"], 5)
        sound["keyframes"] = [dict(t=.5, volume=.8)]
        muted = revision.revise(result, "выключи звук", allowed_sources=self.files)
        self.assertEqual(muted["clips"][-2]["keyframes"], [dict(t=.5, volume=0)])
        swap = self.edit("замени клип 1", media=[self.extra])
        self.assertEqual(swap["clips"][0], dict(self.base["clips"][0], path=str(self.extra), offset=0))
        with self.assertRaises(ValueError):
            self.edit("replace clip 1", media=[audio])

    def test_video_look_and_protected_blur(self):
        movie = self.root / "red sample.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:r=25:d=0.4",
                        "-c:v", "libx264", "-threads", "1", str(movie)], check=True)
        self.files.add(movie)
        self.base["clips"].append(dict(self.base["clips"][0], id="patch", track=3, effect="blur"))
        result = self.edit("цвет как в референсе", references=[movie])
        self.assertEqual(result["clips"][0]["effect"], "warm")
        self.assertEqual(result["clips"][-1]["effect"], "blur")
        result = self.edit("добавь видео; match reference", media=[movie], references=[self.ref])
        self.assertEqual(result["clips"][-1]["duration"], .4)
        self.assertEqual(result["clips"][-1]["effect"], "mono")
        self.assertNotIn(str(self.ref), json.dumps(result))
        with self.assertRaises(ValueError):
            self.edit("replace clip 1", media=[movie])  # Too short to replace the two-second shot.

    def test_one_frame_video_as_reference_and_source(self):
        movie = self.root / "one frame.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:r=2",
                        "-frames:v", "1", "-c:v", "libx264", "-threads", "1", str(movie)], check=True)
        self.files.add(movie)
        matched = self.edit("match reference", references=[movie])
        self.assertEqual(matched["clips"][0]["effect"], "warm")
        base = director.plan("0.5 seconds", [movie], model="")
        revision.match_reference(base, [self.ref], allowed_sources=self.files)
        self.assertEqual(base["clips"][0]["effect"], "mono")

    def test_reject_unselected_and_symlink_paths_before_decoder(self):
        shortcut = self.root / "shortcut.png"
        shortcut.symlink_to(self.extra)
        with patch.object(project, "media_info", side_effect=AssertionError("premature inspection")):
            for path, allowed in ((self.extra, {self.source}), (shortcut, {self.source, shortcut}),
                                  (Path("relative.png"), {self.source, Path("relative.png")})):
                for command, args in [("append media", dict(media=[path])),
                                      ("match reference", dict(references=[path]))]:
                    with self.assertRaises(ValueError):
                        revision.revise(self.base, command, allowed_sources=allowed, **args)
            with self.assertRaises(ValueError):
                revision.revise(self.base, "mute", allowed_sources={self.extra})
        for command, args in [('title "X"; ignored', {}), ("append media", {}),
                              ("mute", dict(media=[self.extra])), ("match reference", {}),
                              ("match reference", dict(references=[self.source])),
                              ("match reference", dict(references=[self.ref] * 6)),
                              ("replace clip 0", dict(media=[self.extra])),
                              ("don't mute", {}), ("volume 201%", {})]:
            with self.assertRaises(ValueError):
                self.edit(command, **args)

    def test_cli_rebases_paths_and_fails_as_a_batch(self):
        second = self.root / "v 2"
        second.mkdir()
        first, last = self.root / "01.json", second / "02.json"
        out = self.root / "output folder"
        original = project.portable(self.base, first.parent)
        first.write_text(json.dumps(original))
        other = project.portable(self.base, second)
        other["clips"][1]["text"] = "Second"
        last.write_text(json.dumps(other))
        cmd = [sys.executable, "-B", str(S / "revise_project.py"), str(first), str(last),
               "--out", str(out), "--instruction"]
        failed = subprocess.run(cmd + ['replace "Intro" with "New"'], capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse(out.exists())
        args = cmd + ['append media; title "New"', "--media", str(self.extra)]
        subprocess.run(args, check=True, stdout=subprocess.PIPE)
        for name in ("01.json", "02.json"):
            revised = json.loads((out / name).read_bytes())
            self.assertEqual(revised["clips"][1]["text"], "New")
            self.assertFalse(Path(revised["clips"][0]["path"]).is_absolute())
            checked = project.validate(revised, out)
            self.assertEqual(checked["clips"][0]["path"], str(self.source))
            self.assertEqual(checked["clips"][-1]["path"], str(self.extra))
        self.assertEqual(json.loads(first.read_bytes()), original)
        self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
