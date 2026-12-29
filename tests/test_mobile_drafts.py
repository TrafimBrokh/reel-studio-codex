"""Test draft snapshot isolation and explicit resolution of missing sources."""
from pathlib import Path
import shutil
import subprocess
import unittest


APP = Path(__file__).resolve().parents[1] / "mobile"


@unittest.skipUnless(shutil.which("node"), "Node.js for mobile logic")
class DraftTests(unittest.TestCase):
    def test_resolve_only_matching_missing_sources(self):
        subprocess.run(["node", "--input-type=module", "-e", r"""
            import assert from 'node:assert/strict';
            import {clip, empty, soundtrack, reopen} from './model.mjs';
            import {draftRecord, resolveFiles} from './drafts.mjs';
            const edit = empty();
            const file = {name:'my video.mp4'}, audio = {name:'voice.wav'};
            edit.cuts.push(clip(file.name, 5), clip(file.name, 5));
            edit.bed = soundtrack(audio.name, 5);
            const assets = new Map([[file.name,{file}]]);
            assert.throws(() => draftRecord(edit, assets));
            assets.set(audio.name, {file:audio});
            const first = draftRecord(edit, assets);
            assert.deepEqual(first.files, [file, audio]);
            const legacy = {data:first.data, files:first.files};
            assert.deepEqual(resolveFiles(edit, new Map(), legacy), first.files);
            edit.name = 'Second';
            edit.bed = soundtrack(audio.name, 6);
            const second = draftRecord(edit, assets);
            assert.notEqual(first.data.name, second.data.name);
            assert.equal(reopen(first.data).bed.frames, 150);
            assert.deepEqual(resolveFiles(edit, new Map(), first), [file]);
            assert.deepEqual(resolveFiles(edit, assets, first), []);
            edit.cuts = [clip('other.mp4', 5)];
            assert.deepEqual(resolveFiles(edit, new Map(), first), []);
        """], cwd=APP, check=True, timeout=15)
