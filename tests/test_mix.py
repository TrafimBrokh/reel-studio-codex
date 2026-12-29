from array import array
from pathlib import Path
import math
import subprocess
import sys
import tempfile
import unittest
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
from mix import mix
from project import validate


class AudioTests(unittest.TestCase):
    def test_audio_timing(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=440:r=48000:d=2",
                            str(path/"tone.wav")], check=True)
            clip = dict(id="sound", track=1, kind="audio", path="tone.wav", speed=2,
                        at=.5, duration=1, fadeOut=.3, volume=.5)
            data = validate(dict(version=2, clips=[clip]), path)
            out = path/"mix.wav"
            self.assertTrue(mix(data, out))
            with wave.open(str(out)) as f:
                self.assertEqual(f.getnframes(), 72000)
                self.assertEqual((f.getframerate(), f.getnchannels()),(48000, 2))
                values = array("h", f.readframes(72000))[::2]
            self.assertEqual(max(map(abs, values[:23000])),0)
            self.assertGreater(max(values[25000:47000]), 600)
            self.assertLess(max(values[-450:]), 120)
            data["clips"][0]["volume"] = 0
            self.assertFalse(mix(data, path/"empty.wav"))

    def test_dialogue_ducks_bed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=220:r=48000:d=2",
                            "-f","lavfi","-i","color=black:s=128x128:d=2","-c:a","aac",
                            str(path/"speech.mp4")], check=True)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=820:r=48000:d=2",
                            str(path/"bed.wav")], check=True)
            clips = [dict(id="clip",kind="video",track=1,path="speech.mp4",at=0,duration=2),
                     dict(id="bed",kind="audio",track=0,path="bed.wav",at=0,duration=2)]
            p = validate(dict(version=2, clips=clips), path)
            def power(duck):
                output = path/str(duck)
                output = output.with_suffix(".wav")
                mix(p, output, duck=duck)
                with wave.open(str(output)) as f:
                    f.setpos(36000)
                    samples = array("h", f.readframes(24000))[::2]
                return abs(sum(n*math.sin(2*math.pi*i*820/48000) for i,n in enumerate(samples)))
            self.assertLess(power(True), .7*power(False))
            subprocess.run(["ffmpeg","-v","error","-i",str(path/"speech.mp4"),"-vn",
                            str(path/"voice.wav")],check=True)
            clips[0].update(kind="audio",path="voice.wav",role="voice")
            p = validate(dict(version=2,clips=clips),path)
            self.assertEqual(p["clips"][0]["role"],"voice")
            self.assertLess(power(True), .7*power(False))
