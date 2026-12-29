"""Check mobile mask geometry, effect rendering and portable edit data."""
from pathlib import Path
import shutil
import subprocess
import unittest


APP = Path(__file__).resolve().parents[1] / "mobile"


@unittest.skipUnless(shutil.which("node"), "Node.js for mobile logic")
class LooksTests(unittest.TestCase):
    def test_mobile_effects(self):
        subprocess.run(["node", "--input-type=module", "-e", r"""
            import assert from 'node:assert/strict';
            import {clip, empty, project, reopen} from './model.mjs';
            import {paint, previewStyle} from './movie.mjs';
            const video = {videoWidth:100, videoHeight:100, clientWidth:720, clientHeight:1280, style:{}};
            const edit = empty(), cut = clip('test.mov', 2);
            edit.cuts.push(cut);
            const drawn = [];
            const ctx = {canvas:{width:720,height:1280}, filter:'none',
              fillRect(){}, save(){}, beginPath(){}, arc(...args){drawn.push(args)},
              ellipse(...args){drawn.push(args)}, roundRect(...args){drawn.push(args)},
              clip(){}, drawImage(){drawn.push(this.filter)}, restore(){drawn.push('restore')}};
            for (const effect of ['mono','warm','cool','vivid','blur']) {
              for (const mask of ['circle','ellipse','rounded']) {
                Object.assign(cut, {effect,mask});
                assert.deepEqual(reopen(project(edit)), edit);
                previewStyle(video, cut);
                paint(ctx,video,cut,0);
                assert.equal(drawn.pop(),'restore');
                assert.notEqual(video.style.filter,'none');
                assert.equal(drawn.pop(), video.style.filter);
                const shape = drawn.pop();
                if (mask === 'rounded') assert.deepEqual(shape.slice(0,4),[0,280,720,720]);
                else assert.deepEqual(shape.slice(0,3),[360,640,360]);
              }
            }
            delete ctx.filter;
            assert.throws(() => paint(ctx,video,cut,0));
            cut.mask = 'unsupported';
            assert.throws(() => project(edit));
        """], cwd=APP, check=True, timeout=15)
