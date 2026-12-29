"""Exercise the microphone tool with simulated permission and Web Audio. No device I/O."""
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

EDIT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
PLUGIN = EDIT / "assets/editor/tools/record.js"

HARNESS = r"""
const assert = require("node:assert/strict"), vm = require("node:vm");
const code = require("node:fs").readFileSync(process.argv[1], "utf8");
const project = {version:2, fps:25, clips:[]}, locked = new Set([0]), assets = [];
let dialog, tool, processor, node, saved, position = 1.711, grants = 0, closed = 0, stopped = 0;
const input = {stop(){ stopped++; }};
const stream = {getTracks:()=>[input], getAudioTracks:()=>[input]};
let permission = () => Promise.resolve(stream);
const mediaDevices = {getUserMedia(options) {
  assert.equal(options.audio, true); assert.equal(options.video, false);
  grants++; return permission();
}};
function toolDialog(){
  const controls = new Map();
  dialog = Object.assign(new EventTarget(), {
    open:true,
    close(){this.open=false; this.dispatchEvent(new Event('close'));},
    querySelector(key){
      if (!controls.has(key))
        controls.set(key, {focus(){}, pause(){}, removeAttribute(){}, load(){}});
      return controls.get(key);
    },
    querySelectorAll(){return [...controls.values()];}
  });
  return dialog;
}
class AudioContext {
  constructor(){
    this.sampleRate = 48000;
    this.audioWorklet = {addModule:async url=>{
      assert.equal(url, "tools/record.js");
      vm.runInNewContext(code, {AudioWorkletProcessor:class {},
        registerProcessor(name, ctor){processor = new ctor();}});
    }};
  }
  async resume(){}
  createMediaStreamSource(s){assert.equal(s, stream); return {connect(){}};}
  async close(){closed++;}
}
class AudioWorkletNode {
  constructor(){
    node = this;
    this.port = processor.port = {postMessage(data){this.onmessage({data});}, close(){}};
  }
  connect(){}
  disconnect(){}
}
const window = Object.assign(new EventTarget(), {AudioContext});
const document = Object.assign(new EventTarget(), {currentScript:{src:"tools/record.js"}});
const control = key => dialog.querySelector("[data-"+key+"]");
const start = () => control("start").onclick();
const context = {window, navigator:{mediaDevices}, document, AudioWorkletNode, project, locked, assets,
  position, pause(){}, clock:String, nextLayer:()=>0, library(){}, uid:()=>"voice1",
  snapTime:t=>Math.round(t*25)/25, clamp:(x,a,b)=>Math.max(a,Math.min(x,b)),
  registerTool:t=>{tool=t;}, toolDialog, URL, Blob, setTimeout, clearTimeout,
  add:c=>project.clips.push(c),
  async request(path, blob, raw){
    assert.match(path, /^import\?name=voice-\d+\.wav$/);
    assert.equal(raw, true); assert.equal(blob.type, "audio/wav");
    saved = Buffer.from(await blob.arrayBuffer());
    return {asset:{path:"mic.wav",duration:(saved.length-44)/96000}};
  }
};
vm.runInNewContext(code, context);
(async()=>{
"""

@unittest.skipUnless(shutil.which("node"), "Requires Node.js with Blob and EventTarget")
class Record(unittest.TestCase):
    def simulate(self, script):
        result = subprocess.run(
            ["node", "-e", HARNESS + script + "\n})().catch(e=>{console.error(e);process.exit(1);});", str(PLUGIN)],
            capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout

    def test_explicit_capture_preview_and_insert(self):
        data = self.simulate(r"""
          tool.run();
          assert.equal(grants, 0);
          await start();
          assert.equal(grants, 1);
          context.position = 2;
          const block = new Float32Array(128);
          block.set([-2, -.5, 0, .5, 2]);
          for(let i=0; i<375; i++) processor.process([[block]]);
          await control("stop").onclick();
          assert.equal(closed, 1); assert.equal(stopped, 1);
          assert.equal(saved, undefined); assert.equal(project.clips.length, 0);
          assert.equal(dialog.querySelector("audio").hidden, false);
          await control("insert").onclick();
          assert.equal(dialog.open, false); assert.equal(assets.length, 1);
          assert.equal(project.clips.length, 1);
          const clip = project.clips[0];
          assert.equal(clip.at, 1.72); assert.equal(clip.track, 1);
          assert.equal(clip.duration, 1); assert.equal(clip.role, "voice");
          assert.equal(clip.kind, "audio"); assert.equal(clip.path, "mic.wav");
          process.stdout.write(saved);
        """)
        with wave.open(io.BytesIO(data)) as wav:
            self.assertEqual(wav.getparams()[:4], (1, 2, 48000, 48000))
            self.assertEqual(struct.unpack("<5h", wav.readframes(5)), (-32768, -16384, 0, 16384, 32767))
        if shutil.which("ffprobe"):
            sys.path.insert(0, str(EDIT / "scripts"))
            from studio import Project
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                path = root / "test project.json"
                path.write_text(json.dumps({"version": 2, "fps": 25, "clips": []}))
                studio = Project(path, root)
                asset = studio.upload("test voice.wav", io.BytesIO(data), len(data))
                self.assertEqual((asset["kind"], asset["duration"]), ("audio", 1.0))

    def test_webkit_fallback_and_native_rate_conversion(self):
        self.simulate(r"""
          window.webkitAudioContext = class extends AudioContext {
            constructor(){super(); this.sampleRate=44100; this.audioWorklet=null;}
            createScriptProcessor(){return node={connect(){}, disconnect(){}};}
          };
          delete window.AudioContext;
          context.OfflineAudioContext = class {
            constructor(channels, frames, rate){
              assert.equal(channels, 1); assert.equal(frames, 4800); assert.equal(rate, 48000);
            }
            createBufferSource(){return {connect(){},start(){}};}
            createBuffer(channels, frames, rate){
              assert.equal(frames, 4410); assert.equal(rate, 44100);
              return {copyToChannel(samples){assert.equal(samples.length, 4410);}};
            }
            async startRendering(){return {getChannelData:()=>new Float32Array(4800)};}
          };
          tool.run();
          await start();
          node.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(4410)}});
          await control("stop").onclick();
          await control("insert").onclick();
          assert.equal(saved.length, 44 + 4800*2);
          assert.equal(stopped, 1); assert.equal(closed, 1);
        """)

    def test_close_while_requesting_permission_or_recording(self):
        self.simulate(r"""
          let grant;
          permission = () => new Promise(resolve=>{grant=resolve;});
          tool.run();
          const pending = start();
          await Promise.resolve();
          dialog.close();
          grant(stream);
          await pending;
          assert.equal(stopped, 1); assert.equal(closed, 1);
          permission = () => Promise.resolve(stream);
          tool.run();
          await start();
          dialog.close();
          assert.equal(stopped, 2); assert.equal(closed, 2);
          assert.equal(saved, undefined); assert.equal(project.clips.length, 0);
        """)

    def test_permission_denied_and_hidden_tab(self):
        self.simulate(r"""
          permission = () => Promise.reject({name:"NotAllowedError"});
          tool.run();
          await start();
          assert.equal(closed, 1); assert.equal(stopped, 0);
          assert.equal(control("start").disabled, false);
          permission = () => Promise.resolve(stream);
          await start();
          document.hidden = true;
          document.dispatchEvent(new Event("visibilitychange"));
          assert.equal(stopped, 1); assert.equal(closed, 2);
          assert.equal(saved, undefined);
          dialog.close();
        """)


if __name__ == "__main__":
    unittest.main()
