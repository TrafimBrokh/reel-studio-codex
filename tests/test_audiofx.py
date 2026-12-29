"""Offline signal and editor tests for clip audio effects."""
from array import array
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import studio
import tool_audiofx as fx


class AudioFX(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="audio effects ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root/"edit.json"

    def ffmpeg(self, *args):
        return subprocess.check_output(["ffmpeg", "-v", "error", "-n", *args], cwd=self.root)

    def signal(self, name="dry audio.wav"):
        self.ffmpeg("-f", "lavfi", "-i", r"aevalsrc=0.25*eq(n\,7200):s=48000:d=1", name)
        return self.root/name

    def samples(self, path):
        return array("f", self.ffmpeg("-i", path, "-map", "0:a", "-ac", "1", "-f", "f32le", "-"))

    def open(self, path, kind="audio", **fields):
        clip = dict(id="test", kind=kind, path=path.name, at=1, track=1, duration=.8, **fields)
        self.path.write_text(json.dumps(dict(version=2, fps=25, clips=[clip])))
        self.session = studio.Project(self.path, self.root)
        return self.session.project

    def run_fx(self, project, action, values=None, **extra):
        data = dict(id="test", action=action, project=project, values=values or {}, **extra)
        return fx.handle(self.session, data)

    def test_preview_clip_window_and_effect_tails(self):
        project = self.open(self.signal(), offset=.05)
        initial = set(self.session.assets)
        for values in ({}, {"echo": 50, "delay": 200}, {"reverb": 60, "decay": 500}):
            src = self.run_fx(project, "preview", values, position=1.04)["src"]
            samples = self.samples(self.session.files[src])
            self.assertEqual(len(samples), round(.76*48000))
            self.assertEqual(samples.index(max(samples)), 2880)
            if "echo" in values:
                self.assertAlmostEqual(samples[2880+9600]/max(samples), .5, delta=.002)
            elif "reverb" in values:
                self.assertGreater(sum(x*x for x in samples[3500:9000]), .001)
                self.assertLess(max(samples[-5000:]), .001)
            else:
                self.assertEqual(max(samples[3500:]), 0)
        self.assertEqual(set(self.session.assets), initial)
        self.assertFalse(any(self.session.storage.iterdir()))

    def test_reopen_and_reedit_from_dry_then_restore(self):
        original = self.signal()
        original_data = original.read_bytes()
        project = self.open(original, volume=.6, offset=.05, fadeIn=.2, role="voice", tag="keep")
        wet = self.run_fx(project, "apply", {"echo": 50, "delay": 200})["project"]
        clip = wet["clips"][0]
        self.assertNotEqual(clip["path"], original.name)
        self.assertFalse(Path(clip["path"]).is_absolute())
        self.assertEqual(self.run_fx(wet, "reset")["project"], project)
        self.session.save(wet)
        self.session = studio.Project(self.path, self.root)
        self.assertNotIn(original.name, self.session.assets)
        self.assertEqual(self.run_fx(wet, "controls")["values"]["echo"], 50)
        edited = self.run_fx(wet, "apply", {"echo": 40, "delay": 300})["project"]
        updated = edited["clips"][0]
        samples = self.samples(updated["path"])
        self.assertEqual(len(samples), 48000)
        self.assertAlmostEqual(samples[7200+9600], 0, places=5)
        self.assertAlmostEqual(samples[7200+14400], .1, delta=.001)
        restored = self.run_fx(edited, "reset")["project"]["clips"][0]
        self.assertEqual(dict(restored, path=original.name), project["clips"][0])
        self.assertEqual((self.root/restored["path"]).read_bytes(), original_data)
        self.assertEqual(original.read_bytes(), original_data)

    def test_cutoffs_eq_and_compression(self):
        self.ffmpeg("-f", "lavfi", "-i", "sine=f=1000:r=48000:d=0.5", "tone.wav")
        source = self.root/"tone.wav"
        dry = max(self.samples(source))
        for key, values, ratio in [
            ("high", dict(highpass=2000), .3), ("low", dict(lowpass=400), .2),
            ("eq", dict(mid=-12), .3), ("compress", dict(threshold=-42, ratio=8), .3)
        ]:
            out = self.root/(key+".wav")
            fx.process(source, out, fx.settings(values))
            self.assertLess(max(self.samples(out)[12000:]), dry*ratio)

    def test_video_keeps_picture_and_delayed_audio(self):
        self.ffmpeg("-f", "lavfi", "-i", "testsrc2=s=64x64:r=25:d=1", "-itsoffset", "0.2",
                    "-f", "lavfi", "-i", r"aevalsrc=0.25*eq(n\,7200):s=48000:d=1",
                    "-c:v", "libx264", "-c:a", "aac", "clip.mp4")
        project = self.open(self.root/"clip.mp4", "video", speed=1.2)
        out = self.run_fx(project, "apply", dict(bass=2, treble=-2, mid=2, ratio=2,
                         highpass=70, lowpass=12000, reverb=25, echo=15))["project"]
        path = out["clips"][0]["path"]
        frames = [self.ffmpeg("-i", p, "-map", "0:v", "-f", "rawvideo", "-")
                  for p in ("clip.mp4", path)]
        self.assertEqual(*frames)
        samples = self.samples(path)
        self.assertAlmostEqual(samples.index(max(samples)), .35*48000, delta=100)
        self.assertAlmostEqual(len(samples), 48000, delta=1024)
        self.assertEqual(out["clips"][0]["speed"], 1.2)

    def test_untrusted_project_and_request(self):
        project = self.open(self.signal())
        secret = self.signal("not imported.wav")
        for values in ({"echo": True}, {"mid": "1,anull"}, {"filter": "amovie=x"},
                       {"reverb": 150}, {"highpass": 2000, "lowpass": 1000}):
            with self.assertRaises(ValueError):
                self.run_fx(project, "apply", values)
        with self.assertRaises(ValueError):
            self.run_fx(project, "apply", source=str(secret))
        project["clips"][0]["audioFx"] = {"source": str(secret)}
        self.session.save(project)
        self.session = studio.Project(self.path, self.root)
        for action in ("controls", "preview", "reset", "apply"):
            with self.assertRaises(ValueError):
                self.run_fx(project, action, {"mid": 3})
        self.assertNotIn(str(secret), self.session.assets)
        self.assertNotIn(secret, self.session.files.values())


if __name__ == "__main__":
    unittest.main()
