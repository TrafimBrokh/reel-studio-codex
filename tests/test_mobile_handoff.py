"""Round-trip synthetic mobile media between the PWA and the desktop adapter."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
S = ROOT/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import mobile_handoff as handoff


class MobileHandoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.bundle = self.root/"Shared edit.reelpack"
        self.out = self.root/"On Mac"

    def node(self, script):
        prelude = """
          import {File} from 'node:buffer';
          import {readFileSync, writeFileSync} from 'node:fs';
          import assert from 'node:assert/strict';
          import {pack, unpack} from '%s/handoff.mjs';
          import {clip, soundtrack} from '%s/model.mjs';
          globalThis.File = File;
        """ % ((ROOT/"mobile").as_uri(), (ROOT/"mobile").as_uri())
        subprocess.run(["node", "--input-type=module", "-e", prelude + script], check=True, cwd=self.root)

    @unittest.skipUnless(shutil.which("node") and shutil.which("ffmpeg"), "Needs Node and FFmpeg")
    def test_phone_to_mac_and_back(self):
        for name, source in [("take 1.mp4", "color=navy:s=64x64:r=30"), ("аудио.wav", "anullsrc")]:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-t", "1",
                            "-threads", "1", name], check=True, cwd=self.root)
        self.node("""
          const names = ['take 1.mp4', 'аудио.wav'];
          const cut = clip(names[0], 1);
          const edit = {name:'Тест',format:'1:1',cuts:[cut, {...cut, text:'Hi'}],bed:soundtrack(names[1],1)};
          assert.throws(() => pack(edit, new Map()));
          const bundle = pack(edit, new Map(names.map(n => [n, {file:new File([readFileSync(n)],n)}])));
          await assert.rejects(() => unpack(bundle.slice(0,-1)));
          await assert.rejects(() => unpack(new Blob([bundle,'x'])));
          writeFileSync('Shared edit.reelpack', new Uint8Array(await bundle.arrayBuffer()));
        """)
        path = handoff.unpack(self.bundle, self.out)
        with self.assertRaises(FileExistsError):
            handoff.unpack(self.bundle, self.out)
        self.assertEqual(len(list(self.out.iterdir())), 3)
        self.assertEqual(json.loads(path.read_bytes())["name"], "Тест")
        back = self.root/"back.reelpack"
        handoff.pack(path, back)
        with self.assertRaises(FileExistsError):
            handoff.pack(path, back)
        self.node("""
          const {edit, files} = await unpack(new Blob([readFileSync('back.reelpack')]));
          assert.equal(edit.cuts[1].text, 'Hi');
          assert.equal(files.length, 2);
          for (const [i, name] of ['take 1.mp4', 'аудио.wav'].entries())
            assert.deepEqual(Buffer.from(await files[i].arrayBuffer()), readFileSync(name));
        """)

    def test_traversal_and_bad_lengths(self):
        data = dict(version=2, mobile=dict(version=1), clips=[dict(path="../out.wav", kind="audio")])
        for name in ("../out.wav", "test.wav"):
            data["clips"][0]["path"] = name
            raw = json.dumps(dict(project=data, files=[dict(name=name, size=1)])).encode()
            self.bundle.write_bytes(handoff.MAGIC + len(raw).to_bytes(4, "big") + raw)
            with self.assertRaises(ValueError):
                handoff.unpack(self.bundle, self.out)
            self.assertFalse(self.out.exists())
            self.assertFalse((self.root/"out.wav").exists())
