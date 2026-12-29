"""Check the mobile shell, editing math and compatibility with the desktop renderer."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "mobile"
sys.path.insert(0, str(ROOT / "plugins/reel-studio/skills/edit/scripts"))
from project import validate


class MobileTests(unittest.TestCase):
    def test_offline_assets(self):
        manifest = json.loads((APP / "app.webmanifest").read_text())
        self.assertEqual(manifest["scope"], "./")
        self.assertEqual(manifest["display"], "standalone")
        worker = (APP / "sw.js").read_text()
        for asset in APP.iterdir():
            if asset.name != "sw.js":
                self.assertIn("'" + asset.name + "'", worker)
        for icon in manifest["icons"]:
            with Image.open(APP / icon["src"]) as image:
                self.assertEqual(icon["sizes"], "%dx%d" % image.size)
        ElementTree.parse(APP / "coast.svg")
        html = (APP / "index.html").read_text()
        js = (APP / "mobile.mjs").read_text()
        self.assertNotIn("https://", html + js + worker)
        self.assertTrue(set(re.findall(r"(?<!\$)\$\('([\w-]+)'\)", js))
                        <= set(re.findall(r'id="([\w-]+)"', html)))

    @unittest.skipUnless(shutil.which("node"), "Node.js for app logic")
    def test_frame_edits_and_desktop_handoff(self):
        for name in ("model.mjs", "mobile.mjs", "sw.js"):
            subprocess.run(["node", "--check", name], check=True, cwd=APP)
        result = subprocess.run(["node", "--input-type=module", "-e", r"""
            import assert from 'node:assert/strict';
            import {clip, empty, locate, total, split, project, reopen} from './model.mjs';
            const edit = empty();
            assert.equal(locate([],0), null);
            const first = clip('Сцена 1.mp4', 1);
            first.start = 2; first.end = 28;
            first.text = 'Заголовок';
            const second = clip('hello.mp4', 1);
            second.fit = 'cover';
            second.muted = true;
            edit.cuts.push(first,second);
            assert.deepEqual(locate(edit.cuts,25), {index:0, local:27});
            assert.deepEqual(locate(edit.cuts,26), {index:1, local:0});
            assert.equal(split(edit.cuts,26), false);
            assert.equal(split(edit.cuts,7), true);
            assert.equal(total(edit.cuts),56);
            assert.equal(edit.cuts[1].start,9);
            edit.cuts.unshift(edit.cuts.pop());
            edit.format = '16:9';
            const data = project(edit);
            assert.deepEqual(reopen(JSON.parse(JSON.stringify(data))), edit);
            assert.throws(() => clip('../wrong.mp4',1));
            assert.throws(() => clip('wrong.mp4',Infinity));
            assert.throws(() => reopen({...data, unknown: true}));
            assert.throws(() => reopen({...data, clips: []}));
            console.log(JSON.stringify(data));
        """], cwd=APP, check=True, text=True, capture_output=True)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=black:s=64x64:r=30:d=1", "-c:v", "libx264",
                            str(root / "hello.mp4")], check=True)
            shutil.copyfile(root / "hello.mp4", root / "Сцена 1.mp4")
            timeline = validate(json.loads(result.stdout), root)
            clips = timeline["clips"]
            self.assertEqual((timeline["width"], timeline["height"]), (1920, 1080))
            self.assertEqual(clips[0]["volume"], 0)
            self.assertAlmostEqual(clips[3]["offset"], 9 / 30)
            self.assertEqual(clips[4]["text"], "Заголовок")
            self.assertAlmostEqual(clips[4]["at"] + clips[4]["duration"], 56 / 30)
