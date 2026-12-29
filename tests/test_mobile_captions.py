"""Check source timing and preservation of titles in mobile captions."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node.js for mobile logic")
class CaptionTests(unittest.TestCase):
    def test_caption_timing(self):
        subprocess.run(["node", "--input-type=module", "-e", r"""
            import assert from 'node:assert/strict';
            import {clip, empty, project, reopen, soundtrack, captionAt} from './model.mjs';
            import {captionsFor, parseSrt} from './cues.mjs';
            const edit = empty();
            edit.cuts.push(clip('first.mp4',2), {...clip('last.mp4',4), start:30, end:90, text:'Title'});
            const cues = parseSrt('1\r\n00:00:00,000 --> 00:00:02,000\r\nOne\r\n\r\n' +
                                  '2\r\n00:00:02,000 --> 00:00:04,000\r\nTwo');
            edit.captions = captionsFor(edit,'v1',cues);
            assert.deepEqual(edit.captions,[{from:60,to:90,text:'One'},{from:90,to:120,text:'Two'}]);
            assert.equal(captionAt(edit,59),undefined);
            assert.equal(captionAt(edit,90).text,'Two');
            assert.equal(captionAt(edit,120),undefined);
            edit.captions = captionsFor(edit,'v0',cues);
            assert.equal(edit.captions.length,3);
            edit.bed = {...soundtrack('voice.wav',3), start:15};
            edit.captions = captionsFor(edit,'a0',cues);
            assert.deepEqual(edit.captions,[{from:0,to:45,text:'One'},{from:45,to:75,text:'Two'}]);
            const data = project(edit);
            assert.equal(data.clips.filter(c => c.caption).length,2);
            assert.deepEqual(reopen(data),edit);
            assert.throws(() => captionsFor(edit,'v1',[{start:1,end:0,text:'bad'}]));
            assert.throws(() => parseSrt('bad'));
            assert.throws(() => project({...edit,captions:[{from:-1,to:0,text:'bad'}]}));
        """], cwd=Path(__file__).resolve().parents[1] / "mobile", check=True, timeout=15)
