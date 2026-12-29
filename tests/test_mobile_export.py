"""Offline checks for mobile recording, composition and portable soundtracks."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "mobile"
sys.path.insert(0, str(ROOT / "plugins/reel-studio/skills/edit/scripts"))
from project import validate


def node(code):
    return subprocess.run(
        ["node", "--input-type=module", "-e", """
        import assert from 'node:assert/strict';
        import {clip, empty, paths, project, reopen, soundtrack, split} from './model.mjs';
        import {opacity, outputSize, paint, recordMovie, recordType} from './movie.mjs';
        """ + code], cwd=APP, check=True, text=True, stdout=subprocess.PIPE, timeout=15
    ).stdout


@unittest.skipUnless(shutil.which("node"), "Node.js for mobile recording tests")
class MobileExportTests(unittest.TestCase):
    def test_audio_draft_and_desktop_handoff(self):
        data = json.loads(node(r"""
            const edit = empty();
            edit.cuts.push(clip('red square.mp4', 1));
            const old = project(edit);
            assert.deepEqual(old.mobile, {version:1,lengths:[30]});
            assert.deepEqual(reopen(old), edit);
            Object.assign(edit.cuts[0], {volume:.45, text:'Проба', fade:true, fontSize:50});
            split(edit.cuts, 15);
            edit.cuts[1].muted = true;
            edit.bed = {...soundtrack('background track.wav', 1), start:6, volume:.2};
            assert.deepEqual(paths(edit), ['red square.mp4', 'background track.wav']);
            const data = project(edit);
            assert.deepEqual(reopen(JSON.parse(JSON.stringify(data))), edit);
            assert.throws(() => soundtrack('../outside.wav', 1));
            assert.throws(() => soundtrack('movie.mp4', 1));
            assert.throws(() => project({...edit, bed:{...edit.bed, start:30}}));
            assert.throws(() => project({...edit, bed:{...edit.bed, volume:3}}));
            assert.throws(() => reopen({...data, clips:data.clips.slice(0,-1)}));
            console.log(JSON.stringify(data));
        """))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=red:s=64x64:r=30:d=1", "-c:v", "libx264",
                            str(root / "red square.mp4")], check=True)
            with wave.open(str(root / "background track.wav"), "wb") as track:
                track.setparams((1, 2, 8000, 0, "NONE", "NONE"))
                track.writeframes(bytes(16000))
            one, title, two, _, bed = validate(data, root)["clips"]
            self.assertEqual((one["volume"], two["volume"]), (.45, 0))
            self.assertEqual((title["fontSize"], title["fadeOut"]), (50, .25))
            self.assertEqual((bed["track"], bed["offset"], bed["duration"], bed["volume"]),
                             (2, .2, .8, .2))

    def test_canvas_and_supported_formats(self):
        node(r"""
            assert.deepEqual(outputSize('9:16', 720), [720,1280]);
            assert.deepEqual(outputSize('16:9', 1080), [1920,1080]);
            assert.deepEqual(outputSize('1:1', 720), [720,720]);
            assert.equal(recordType(null, true), null);
            assert.equal(recordType({isTypeSupported: () => false}, true), null);
            assert.equal(recordType({isTypeSupported: type => type === 'video/mp4'}, true), 'video/mp4');
            assert.equal(recordType({isTypeSupported: type => type.includes('webm')}, true),
                         'video/webm;codecs=vp8,opus');
            const video = {videoWidth:100, videoHeight:100};
            const cut = {...clip('red square.mp4', 1), text:'One two\nFour', fade:true};
            const drawn = [], words = [];
            const ctx = {canvas:{width:720,height:1280}, fillRect(){},
              drawImage(...args){drawn.push(args)}, strokeText(){},
              fillText(line){words.push(line)}, measureText(s){return {width:s.length * 100}}};
            paint(ctx, video, cut, .15);
            assert.deepEqual(drawn[0], [video, 0,280,720,720]);
            assert.deepEqual(words, ['One','two','Four']);
            assert.equal(ctx.globalAlpha,.5);
            assert.equal(opacity(cut,1),0);
            paint(ctx, video, {...cut, fit:'cover'}, .5);
            assert.deepEqual(drawn[1], [video,-280,0,1280,1280]);
            assert.equal(ctx.globalAlpha,1);
        """)

    def test_recording_lifecycle_with_fake_media_clock(self):
        node(r"""
            // Exercise the real orchestration with deterministic media clocks and fake codecs.
            if (!globalThis.File) globalThis.File = (await import('node:buffer')).File;
            const events = [], painted = [], gains = [];
            class Player {
              readyState = 4;
              videoWidth = 640; videoHeight = 360;
              currentTime = 0;
              play() { this.running = true; return Promise.resolve(); }
              pause() { this.running = false; }
              removeAttribute(name) { delete this[name]; }
              load() {}
            }
            const video = new Player(), audio = new Player();
            globalThis.requestAnimationFrame = fn => setImmediate(() => {
              for (const media of [video,audio]) if (media.running) media.currentTime += 1/30;
              fn();
            });
            const track = () => ({stop() { events.push('release'); }});
            globalThis.AudioContext = class {
              state = 'running';
              createGain() {
                const gain = {value:0};
                gains.push(gain);
                return {gain, connect(){}};
              }
              createMediaElementSource() { return {connect(){}}; }
              createMediaStreamDestination() { return {stream:{getAudioTracks:() => [track()]}}; }
              async resume() {}
              async close() { events.push('close'); }
            };
            globalThis.MediaRecorder = class {
              static isTypeSupported(type) { return type.startsWith('video/webm'); }
              state = 'inactive';
              start() { events.push('start'); this.state = 'recording'; }
              pause() { events.push('pause'); this.state = 'paused'; }
              resume() { events.push('resume'); this.state = 'recording'; }
              stop() {
                events.push('stop'); this.state = 'inactive';
                queueMicrotask(() => {
                  this.ondataavailable({data:new Blob(['media'], {type:'video/webm'})});
                  this.onstop();
                });
              }
            };
            const canvas = {
              captureStream(fps) {
                assert.equal(fps,30);
                const tracks = [track()];
                return {getTracks:() => tracks, addTrack:t => tracks.push(t)};
              },
              getContext() {return {canvas:this, fillRect(){},
                drawImage(media) {painted.push([media.src, media.currentTime, audio.currentTime])}};}
            };
            const edit = empty();
            edit.cuts.push({...clip('one.mp4',1), start:9, end:12, volume:.6},
                           {...clip('two.mp4',1), end:5, muted:true});
            edit.bed = {...soundtrack('bed.wav',1), start:3};
            const assets = new Map(paths(edit).map(path => [path,{url:path}]));
            const controller = new AbortController();
            const opts = {canvas, video, audio, signal:controller.signal, resolution:720, progress(){}};
            await assert.rejects(recordMovie(edit, new Map(), opts), /one.mp4/);
            const file = await recordMovie(edit, assets, opts);
            assert.equal(file.type,'video/webm');
            assert.match(file.name,/\.webm$/);
            assert.equal(file.size,5);
            assert.deepEqual(painted[0], ['one.mp4',.3,.1]);
            assert.deepEqual(painted.find(p => p[0]==='two.mp4'), ['two.mp4',0,.2]);
            assert.deepEqual(gains.map(g => g.value), [0,.3]);
            assert.deepEqual(events, ['start','pause','resume','stop','release','release','close']);
            events.length = 0;
            await assert.rejects(recordMovie(edit, assets, {...opts, progress:() => controller.abort()}),
                                 {name:'AbortError'});
            assert.deepEqual(events, ['start','stop','release','release','close']);
            assert.equal(video.running,false);
            assert.equal(audio.running,false);
        """)
