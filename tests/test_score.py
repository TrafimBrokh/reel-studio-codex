"""Exercise the local Sound handoff using silence and non-musical noise."""
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"


class ScoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reel score ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=64x64:r=25:d=1",
                        "-f","lavfi","-i","anullsrc=d=1","-c:v","libx264","-c:a","aac",
                        str(self.root/"secret.mp4")],check=True)
        self.project = self.root/"p.json"
        data = dict(name="Private", version=2, fps=25, clips=[
            dict(track=0, id="score-1", kind="video", path="secret.mp4", at=0, duration=.4),
            dict(track=0, id="two", kind="video", path="secret.mp4", at=.4, duration=.56)])
        self.project.write_text(json.dumps(data))

    def command(self, action, *options, succeeds=True):
        r = subprocess.run([sys.executable,"-B",str(S/"score.py"),action,"p.json",*options],
                           capture_output=True,text=True,cwd=self.root)
        self.assertEqual(r.returncode == 0,succeeds,r.stderr)

    def test_prepare(self):
        self.command("prepare","--prompt","Quiet instrumental","--out","plan")
        text = (self.root/"plan/request.json").read_text()
        self.assertNotIn("secret",text)
        self.assertNotIn("Private",text)
        self.assertEqual(json.loads(text)["seconds"],1)
        self.assertIn("0.4",json.loads(text)["caption"]["description"])
        self.assertEqual(json.loads((self.root/"plan/timing.json").read_text())["duration"],.96)
        self.command("prepare","--prompt","x","--out","plan",succeeds=False)

    def test_silent_preview_respects_solo_and_mute(self):
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","anoisesrc=d=1:r=48000:seed=9",
                        str(self.root/"bed.wav")],check=True)
        data = json.loads(self.project.read_text())
        data["clips"].append(dict(track=1, id="guide", kind="audio", path="bed.wav",
                                  at=0, duration=.96))
        data["trackSettings"] = {"1": {"solo": True, "mute": True}}
        self.project.write_text(json.dumps(data))
        self.command("apply","bed.wav","--out","silent","--preview")
        with wave.open(str(self.root/"silent/mix.wav")) as audio:
            self.assertEqual((audio.getnchannels(), audio.getframerate(), audio.getnframes()),
                             (2, 48000, 46080))
            self.assertFalse(any(audio.readframes(46080)))

    def test_apply_and_mix(self):
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","anoisesrc=d=0.3:r=48000:seed=9",
                        str(self.root/"bed.wav")],check=True)
        src = self.project.read_bytes()
        args = ["bed.wav","--out","nested/result","--gain-db","-20","--preview"]
        self.command("apply",*args,succeeds=False)
        self.command("apply",*args,"--loop")
        out = self.root/"nested/result"
        clips = json.loads((out/"project.json").read_text())["clips"]
        self.assertEqual((out/clips[0]["path"]).resolve(),(self.root/"secret.mp4").resolve())
        self.assertEqual(clips[-1]["volume"],.1)
        self.assertEqual(clips[-1]["id"],"score-2")
        self.assertEqual(self.project.read_bytes(),src)
        for file in ("mix.wav","score.wav"):
            with wave.open(str(out/file)) as f:
                self.assertEqual(f.getnframes(),46080)
                self.assertEqual(f.getnchannels(),2)
                self.assertTrue(any(f.readframes(46080)))
