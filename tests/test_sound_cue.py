import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
from sound_cue import place


class Cue(unittest.TestCase):
    def test_insert(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root/"test.wav"
            with wave.open(str(wav),"wb") as w:
                w.setparams((1,2,48000,0,"NONE",""))
                w.writeframes(bytes(48000))
            project = root/"p.json"
            project.write_text(json.dumps(dict(version=2,fps=50,clips=[],
                markers=[dict(at=.317,label="Cut")],trackSettings={"0":{"mute":True}})))
            out = root/"edit/first.json"
            one = place(project,wav,out,marker="Cut")
            self.assertEqual((one["at"],one["track"],one["duration"]),(.32,1,.5))
            self.assertEqual((out.parent/one["path"]).resolve(),wav.resolve())
            with self.assertRaises(FileExistsError):
                place(project,wav,out)
            with self.assertRaises(ValueError):
                place(project,wav,root/"bad.json",marker="Not here")
            two = place(out,wav,root/"second.json",at=.4,role="voice")
            self.assertEqual(two["role"],"voice")
            self.assertEqual(two["track"],2)
            self.assertEqual(json.loads(project.read_text())["clips"],[])
