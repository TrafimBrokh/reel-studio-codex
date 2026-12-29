"""Run the mobile job client with fake upload, progress, reconnect and results."""
from pathlib import Path
import re
import shutil
import subprocess
import unittest


APP = Path(__file__).resolve().parents[1] / "mobile"


class AssistTests(unittest.TestCase):
    def test_control_ids(self):
        names = set(re.findall(r'id="([\w-]+)"', (APP / "index.html").read_text()))
        for module in APP.glob("*.mjs"):
            js = module.read_text()
            self.assertTrue(set(re.findall(r"(?<!\$)\$\('([\w-]+)'\)", js)) <= names, module)

    @unittest.skipUnless(shutil.which("node"), "Node.js for mobile logic")
    def test_jobs(self):
        subprocess.run(["node", "--input-type=module", "-e", r"""
            import assert from 'node:assert/strict';
            import {clip, empty, soundtrack} from './model.mjs';
            import {submission, checkSource, upload, readJob, monitorJob} from './assist.mjs';
            if (!globalThis.File) globalThis.File = (await import('node:buffer')).File;
            const source = new File(['mock video'],'source one.mp4');
            const audio = new File(['mock audio'],'audio.wav');
            const assets = new Map([[source.name,{file:source}],[audio.name,{file:audio}]]);
            const edit = empty();
            edit.cuts.push(clip(source.name,2),clip(source.name,2));
            edit.bed = soundtrack(audio.name,4);
            const {form} = submission(edit,assets,'render');
            assert.deepEqual(form.getAll('files').map(f => f.name),[source.name,audio.name]);
            assert.equal(JSON.parse(form.get('project')).version,2);
            const speech = submission(edit,assets,'captions','a0');
            assert.equal(speech.form.get('source'),'a0');
            assert.deepEqual(speech.form.getAll('files').map(f => f.name),[audio.name]);
            checkSource(edit,assets,speech.job);
            assert.throws(() => checkSource(edit,assets,{...speech.job,size:99}));
            assert.throws(() => submission(edit,new Map(),'render'));
            let sent = 0, progress;
            globalThis.XMLHttpRequest = class {
              upload = {};
              open(method,url) { assert.equal(method,'POST'); assert.equal(url,'/api/mobile/jobs'); }
              setRequestHeader(k,v){assert.deepEqual([k,v],['Authorization','Bearer fixture']);}
              send(data) {
                sent++;
                assert.equal(data,form);
                this.upload.onprogress({lengthComputable:true,loaded:1,total:4});
                this.status = 202;
                this.response = {id:'job-1'};
                this.onload();
              }
            };
            await assert.rejects(upload(form,'',()=>{}));
            const id = await upload(form,'fixture',p => progress=p);
            assert.equal(progress,.25);
            let attempts = 0;
            globalThis.fetch = async (url,options) => {
              assert.equal(options.headers.Authorization,'Bearer fixture');
              assert.equal(options.redirect,'error');
              if (url.endsWith('/result')) return new Response('movie',{headers:{'Content-Type':'video/mp4'}});
              assert.equal(url,'/api/mobile/jobs/job-1');
              attempts++;
              if (attempts === 1) throw TypeError('offline');
              return new Response(JSON.stringify({state:attempts===2?'running':'done', progress:50}));
            };
            await assert.rejects(readJob('../escape','fixture'));
            const updates = [];
            const done = await new Promise(resolve => {
              monitorJob(() => readJob(id,'fixture'), data => updates.push(data), resolve, 2);
            });
            assert.equal(done.state,'done');
            assert.equal(updates[1].progress,50);
            assert.equal(sent,1);
            assert.equal(attempts,3);
            assert.equal(await (await readJob(id,'fixture',true)).text(),'movie');
            globalThis.fetch = async () => new Response('{"segments":[]}');
            assert.deepEqual(await readJob(id,'fixture',true),{segments:[]});
            globalThis.fetch = async () => new Response('',{status:401});
            await assert.rejects(readJob(id,'fixture'), /ключ/);
        """], cwd=APP, check=True, timeout=15)
