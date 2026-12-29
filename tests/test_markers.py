"""Timeline marker precision, export and privacy."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import jobs
import project
import timeline


class Markers(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = dict(version=2,fps=25,clips=[dict(kind="text",text="Hi",id="a",track=1,at=0,duration=2)],
                        markers=[dict(at=.202,label="Private note")])
            clean = project.validate(data,root)
            self.assertEqual(clean["markers"][0]["at"],.2)
            timeline.outputs(clean,root,root,False)
            self.assertIn("Private note",(root/"build.md").read_text())
            self.assertEqual(json.loads((root/"project.json").read_text()),clean)
            self.assertNotIn("markers",jobs.bundle(data)[0])
            data["markers"][0]["at"] = -1
            with self.assertRaises(ValueError):
                project.validate(data,root)
