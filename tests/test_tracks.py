import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import jobs
import project
import timeline
import tracks


class Tracks(unittest.TestCase):
    def data(self):
        return dict(version=2,clips=[
            dict(kind="text",text="A",track=1,id="a",at=0,duration=2,caption=True,
                 keyframes=[dict(t=1,opacity=1)]),
            dict(kind="text",text="B",track=2,id="b",at=0,duration=1,volume=.6)],
            trackSettings={"1":{"hidden":True,"group":"Sensitive","name":"Private notes"},
                           "2":{"solo":True,"gain":.5}})

    def test_mix_copy(self):
        original = project.validate(self.data(),Path.cwd())
        a,b = tracks.bus(original)["clips"]
        self.assertEqual((a["volume"],a["opacity"],a["keyframes"][0]["opacity"]),(0,0,0))
        self.assertEqual(b["volume"],.3)
        self.assertTrue(original["clips"][0]["caption"])
        remote = jobs.bundle(original)[0]
        self.assertNotIn("Sensitive",str(remote))
        self.assertNotIn("Private notes",str(remote))
        self.assertEqual(tracks.bus(remote)["clips"],[dict(c,id=f"clip{i}") for i,c in enumerate([a,b])])

    def test_validation(self):
        for row in ({"mute":1},{"gain":3},{"name":"a\nb"}):
            with self.assertRaises(ValueError):
                project.validate(dict(self.data(),trackSettings={"0":row}),Path.cwd())

    def test_hidden_captions(self):
        clean = project.validate(self.data(),Path.cwd())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            timeline.outputs(clean,root,root,False)
            self.assertFalse((root/"captions.srt").exists())
            saved=json.loads((root/"project.json").read_text())
            self.assertTrue(saved["clips"][0]["caption"])
            self.assertEqual(saved["trackSettings"],clean["trackSettings"])
