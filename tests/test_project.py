import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from project import assemble, from_plan, portable, validate


class ProjectTests(unittest.TestCase):
    def test_validate(self):
        title = dict(id="hello", kind="text", text="Hello", track=1, at=0, duration=2)
        def read(clips):
            return validate({"version":2, "clips":clips}, Path.cwd())
        clip = read([title])["clips"][0]
        self.assertEqual((clip["x"], clip["y"], clip["scale"]), (.5,.5,1))
        self.assertNotIn("scale", title)
        for edit in [dict(at=-1), dict(duration=.001), dict(x=float("nan")), dict(maskPath=[[1,1]]),
                     dict(keyframes=[{"t":5,"x":1}]), dict(opacity=1.1), dict(effect="bogus")]:
            with self.assertRaises(ValueError):
                read([dict(title, **edit)])
        with self.assertRaises(ValueError):
            read([title, title])

    def test_import_and_retime(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            video = root/"test source.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=96x128:r=30:d=3",
                            "-c:v","libx264", str(video)], check=True)
            self.assertEqual(assemble([video, video])[1]["at"], 3)
            plan, srt = root/"plan.json", root/"input.srt"
            plan.write_text(json.dumps({"source":video.name,"keep":[[0,1],[2,3]]}))
            srt.write_text("1\n00:00:02,200 --> 00:00:02,700\nA caption\n")
            clips = from_plan(plan, srt)
            self.assertEqual([clip["at"] for clip in clips], [0,1,1.2])
            p = validate(dict(version=2, clips=clips), root)
            moved = portable(p, root)
            self.assertEqual(moved["clips"][0]["path"],video.name)
            self.assertEqual(validate(moved,root), p)
            clips[1]["speed"] = 4
            with self.assertRaises(ValueError):
                validate(dict(version=2, clips=clips), root)
