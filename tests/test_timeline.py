import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
from reel import probe
from timeline import render

@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
class RenderTests(unittest.TestCase):
    def test_render_formats_and_sidecars(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            title = dict(id="test",track=0,kind="text",text="OK",duration=.4,at=0,
                         fontSize=40, caption=True)
            data = dict(version=2, width=320, height=180, clips=[title])
            for fmt, codec in (("mp4","h264"),("webm","vp9")):
                history = []
                video = render(data, p, p/fmt, size="160x90", fmt=fmt, progress=history.append)
                info = probe(video)
                self.assertEqual((info["width"],info["height"],info["codec"]),(160,90,codec))
                self.assertAlmostEqual(info["duration"], .4, delta=.04)
                self.assertEqual(history, sorted(history))
                self.assertEqual(history[-1],1)
                self.assertIn("00:00:00,400", (p/fmt/"captions.srt").read_text())
                self.assertEqual(json.loads((p/fmt/"project.json").read_text())["clips"][0]["fontSize"],20)
                with self.assertRaises(FileExistsError):
                    render(data, p, p/fmt)
            self.assertEqual(title["fontSize"],40)
