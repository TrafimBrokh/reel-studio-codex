"""Exercise the installed share target without a browser or external services."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


APP = Path(__file__).resolve().parents[1] / "mobile"


@unittest.skipUnless(shutil.which("node"), "Node.js for mobile logic")
class ReferenceTests(unittest.TestCase):
    def test_share_and_local_library(self):
        manifest = json.loads((APP / "app.webmanifest").read_text())
        share = manifest["share_target"]
        self.assertEqual((share["method"], share["enctype"]), ("POST", "multipart/form-data"))
        self.assertIn("video/*", share["params"]["files"][0]["accept"])
        subprocess.run(["node", "--input-type=module", "-e", r"""
            import assert from 'node:assert/strict';
            import './references.mjs';
            if (!globalThis.File) globalThis.File = (await import('node:buffer')).File;
            const target = JSON.parse(process.argv[1]);
            const form = new FormData();
            form.set('text', 'A video https://youtu.be/example?t=30 and more');
            const {records} = ReelReferences;
            assert.equal(records(form)[0].url, 'https://youtu.be/example?t=30');
            form.set('text', 'javascript:broken');
            assert.throws(() => records(form));
            form.set('text', 'https://user:pass@example.org');
            assert.throws(() => records(form));
            form.set('url', 'https://example.org/');
            const key = target.params.files[0].name;
            form.set(key, new File(['mock'], '../example.mp4'));
            assert.throws(() => records(form));
            form.set(key, new File(['mock'], 'video 1.mp4'));
            assert.equal(records(form)[0].file.name, 'video 1.mp4');
            form.append(key, new File(['mock'], 'video 2.mov'));
            assert.equal(records(form).length, 2);
            const scope = 'https://example.org/editor/';
            const events = {};
            globalThis.self = {registration: {scope}, addEventListener(k,f) { events[k] = f; }};
            globalThis.importScripts = () => {};
            let stored;
            ReelReferences.save = async data => { stored = records(data); };
            await import('./sw.js');
            const request = {method: 'POST', mode: 'navigate', headers: new Headers(),
              url: new URL(target.action, scope).href, formData: async () => form};
            let reply;
            const send = async req => {
              reply = null;
              events.fetch({request:req, respondWith(p){reply = p;}});
              return reply;
            };
            const response = await send(request);
            assert.equal(response.status, 303);
            assert.equal(response.headers.get('Location'), scope + '#references');
            assert.equal(stored.length, 2);
            assert.equal(await send({...request, url:scope + 'api/mobile/jobs'}), null);
            request.headers.set('Sec-Fetch-Site', 'cross-site');
            assert.equal((await send(request)).headers.get('Location'), scope + '#reference-error');
        """, json.dumps(share)], cwd=APP, check=True, timeout=15)
