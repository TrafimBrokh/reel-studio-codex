"""Simulate Web Audio, chat events and the offline speech process without a microphone."""
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

EDIT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(EDIT / "scripts"))
import tool_voice_chat as voice


class VoiceChat(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="voice test ")
        self.addCleanup(work.cleanup)
        data = Path(work.name)
        for file in ("speech/bin/python", "models/base/model.bin", "models/base/tokenizer.json",
                     "models/base/config.json"):
            (data / file).parent.mkdir(exist_ok=True, parents=True)
            (data / file).touch()
        paths = patch.multiple(voice, DATA=data, SPEECH=data / "speech")
        paths.start()
        self.addCleanup(paths.stop)
        self.raw = b"\x00\x01" * 8000
        self.request = dict(rate=16000, pcm=base64.b64encode(self.raw).decode(), language="ru")

    def test_local_recognizer_and_cleanup(self):
        files = []

        def recognize(command, **kwargs):
            self.assertEqual(command[1:4], ["-I", "-B", str(voice.TRANSCRIBE)])
            self.assertEqual(command[7:], ["--language", "ru"])
            self.assertEqual(kwargs["env"]["HF_HUB_OFFLINE"], "1")
            self.assertGreater(kwargs["timeout"], 0)
            audio, words = Path(command[4]), Path(command[6])
            files.extend([audio, words])
            with wave.open(str(audio)) as source:
                self.assertEqual(source.getparams()[:4], (1, 2, 16000, 8000))
                self.assertEqual(source.readframes(8000), self.raw)
            words.write_text(json.dumps([{"text": "Сделай"}, {"text": "тише."}]), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        with patch.object(voice.subprocess, "run", recognize):
            result = voice.handle(None, self.request)
        self.assertEqual(result, {"text": "Сделай тише."})
        self.assertFalse(any(path.exists() for path in files))

    def test_limits_and_no_user_paths(self):
        with patch.object(voice.subprocess, "run") as process:
            for field in [dict(rate=True), dict(rate=96000.0), dict(rate=0), dict(rate=999999),
                          dict(pcm=None), dict(pcm="!!!"), dict(pcm=""), dict(pcm="A" * 900000),
                          dict(pcm=base64.b64encode(self.raw + b"x").decode()),
                          dict(language="../other"), dict(pcm="file:///tmp/voice")]:
                with self.assertRaises(ValueError):
                    voice.handle(None, dict(self.request, **field))
            with voice.RECOGNIZER, self.assertRaisesRegex(ValueError, "предыдущую"):
                voice.handle(None, self.request)
            process.assert_not_called()

    def test_failure_cleanup_and_retry(self):
        with patch.object(voice.subprocess, "run") as process:
            process.side_effect = [subprocess.TimeoutExpired("speech", 60),
                                   subprocess.CompletedProcess([], 2, stderr=b"no timed speech detected")]
            for reason in ["минут", "разобрать"]:
                with self.assertRaisesRegex(ValueError, reason):
                    voice.handle(None, dict(self.request, language="auto"))
                command = process.call_args.args[0]
                self.assertNotIn("--language", command)
                self.assertFalse(Path(command[4]).parent.exists())

    @unittest.skipUnless(shutil.which("node"), "Requires Node.js")
    def test_web_audio_and_revisions(self):
        for case in (SIMULATION, INTEGRATION):
            result = subprocess.run(["node", "-e", case, str(EDIT / "assets/editor/tools")],
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)


SIMULATION = r"""
const assert = require("node:assert/strict"), vm = require("node:vm"), fs = require("node:fs");
const code = name => fs.readFileSync(process.argv[1] + "/" + name + ".js", "utf8");
let device = 0, stopped = 0, closed = 0, processor, body, text = "Сделай тише.";
let pending = false, previous = "", cancelled = 0, sent = [], recognize = () => ({text});
const stream = {getTracks:()=>[track], getAudioTracks:()=>[track]}, track = {stop(){stopped++;}};
let permit = async () => stream;
const navigator = {mediaDevices:{getUserMedia(options){
  assert.equal(options.audio, true); assert.equal(options.video, false);
  device++; return permit();
}}};
class AudioContext {
  constructor() {
    this.sampleRate = 16000;
    this.audioWorklet = {addModule:async url=>{
      assert.equal(url,"http://127.0.0.1/tools/record.js");
      vm.runInNewContext(code("record"), {AudioWorkletProcessor:class {},
        registerProcessor(name, ctor){processor = new ctor();}});
    }};
  }
  async resume(){}
  createMediaStreamSource(s){assert.equal(s, stream); return {connect(){}};}
  async close(){closed++;}
}
class AudioWorkletNode {
  constructor(ctx, name) {
    assert.equal(name,"reel-voice-input");
    this.port = processor.port = {postMessage(data){this.onmessage({data});}, close(){}};
  }
  connect(){}
  disconnect(){}
}
const fields = {}, create = () => Object.assign(new EventTarget(), {
  setAttribute(){}, focus(){}, select(){}, click(){return this.onclick();},
  querySelector(q){return fields[q] ??= create();}
});
const window = Object.assign(new EventTarget(), {AudioContext});
const document = Object.assign(new EventTarget(), {
  currentScript:{src:"http://127.0.0.1/tools/voice_chat.js"},createElement:create
});
const project = {version:2, clips:[]};
const dialog = create(), prompt = create(), ask = create();
let status, replace;
dialog.open = true;
dialog.querySelector = () => null;
prompt.after = (tools, note)=>status=note;
prompt.maxLength = 1200;
prompt.value = "";
ask.before = button=>replace=button;
const emit = (name, detail) => document.dispatchEvent(Object.assign(new Event("reel:chat-"+name), {detail}));
function setBusy(value) { pending = value; emit("busy", {dialog, busy:pending}); }
vm.runInNewContext(code("voice_chat"), {window, navigator, document, AudioWorkletNode, URL, btoa,
  project, setTimeout, clearTimeout, async request(path, data) {
    assert.equal(path,"tool/voice_chat"); body=data; return recognize();
  }
});
emit("open", {dialog, prompt, ask, busy:()=>pending, lastPrompt:()=>previous,
  cancelPending(){cancelled++;previous="";setBusy(false);},
  send(value){sent.push(value);previous=value;prompt.value="";setBusy(true);}
});
const mic = fields["[data-mic]"], cancel = fields["[data-discard]"], revise = fields["[data-revise]"];
fields.select.value = "ru";
const samples = new Float32Array(4000);
samples.set([-2, 0, 2]);
const speak = () => processor.process([[samples]]);
(async()=>{
  assert.equal(device,0);
  assert(revise.hidden);
  prompt.value = "Пожалуйста,";
  await mic.click(); speak(); await mic.click();
  assert.equal(body.language,"ru"); assert.equal(body.rate,16000);
  assert.equal(body.project,project); assert.equal(project.clips.length,0);
  assert.deepEqual([...Buffer.from(body.pcm,"base64").subarray(0,6)], [0,128,0,0,255,127]);
  assert.equal(stopped,1); assert.equal(closed,1);
  assert.equal(prompt.value,"Пожалуйста, Сделай тише.");
  assert.equal(sent.length,0);

  previous="первый запрос"; setBusy(true);
  assert(!replace.hidden);
  prompt.value="исправленный запрос";
  replace.click();
  assert.deepEqual(sent,["исправленный запрос"]);
  revise.click();
  assert.equal(cancelled,1); assert(!pending); assert.equal(prompt.value,"исправленный запрос");

  previous="старый запрос"; prompt.value=""; setBusy(true);
  await mic.click(); speak(); await mic.click();
  assert.equal(cancelled,2); assert.equal(prompt.value,text);
  assert.equal(sent.length,1); assert(replace.hidden);

  let finish;
  recognize = () => new Promise(resolve=>finish=resolve);
  await mic.click(); speak();
  const waiting = mic.click();
  cancel.click(); prompt.value="новая команда";
  finish({text:"устаревший ответ"}); await waiting;
  assert.equal(prompt.value,"новая команда");

  permit = async()=>{throw {name:"NotAllowedError"};};
  await mic.click(); assert.match(status.textContent,/Разрешите/);
  permit = async()=>stream;
  await mic.click();
  document.hidden=true; document.dispatchEvent(new Event("visibilitychange"));
  assert.equal(stopped,4);
  document.hidden=false;
  let grant;
  permit = () => new Promise(resolve=>grant=resolve);
  const permission = mic.click();
  dialog.open=false; dialog.dispatchEvent(new Event("close"));
  grant(stream); await permission;
  assert.equal(stopped,5); assert.equal(closed,6);
})().catch(error=>{console.error(error);process.exit(1);});
"""


# Run the real chat and voice plugins together. An earlier planner response and
# an earlier validation response must both be inert after a replacement.
INTEGRATION = r"""
const assert = require("node:assert/strict"), vm = require("node:vm"), fs = require("node:fs");
let launcher, replace, edits = 0;
const fields = {}, queue = [];
function create(){
  return Object.assign(new EventTarget(), {
    children:[], append(...items){
      for(const item of items) {
        this.children.push(item);
        item.parent=this;
        this.lastChild=item;
      }
    },
    focus(){}, select(){}, after(){}, setAttribute(){},
    remove(){
      this.removed=true;
      if(this.parent){
        const {children}=this.parent;
        children.splice(children.indexOf(this),1);
        this.parent.lastChild=children.at(-1);
        this.parent=null;
      }
    },
    before(button){replace=button;}, click(){return this.onclick();},
    getContext(){return {drawImage(){}};}, toDataURL(){return "";},
    querySelector(q){return fields[q] ??= create();}, querySelectorAll(){return [];}
  });
}
const document=Object.assign(new EventTarget(), {
  currentScript:{src:"http://127.0.0.1/tools/voice_chat.js"},createElement:create
});
const dialog=create();
dialog.open = true;
const context = {window:new EventTarget(),document,URL,structuredClone,
  CustomEvent:class extends Event {constructor(type, options){super(type);this.detail=options.detail;}},
  $:name=>({before(button){launcher=button;},width:8,height:8}),
  project:{version:2,clips:[]}, selected:null, assets:[], scenes:[], position:0, locked:new Set(),
  pause(){}, snapshot:()=>"", current:()=>null, getRange:()=>null, clock:String, toolDialog:()=>dialog,
  request:(path, data)=>new Promise(resolve=>queue.push({path, data, resolve})), edit:()=>{edits++;}
};
vm.createContext(context);
for (const name of ["chat", "voice_chat"])
  vm.runInContext(fs.readFileSync(process.argv[1]+"/"+name+".js","utf8"),context);
launcher.click();
(async()=>{
  const prompt=fields.textarea, history=fields[".chatHistory"];
  prompt.value="seek 1";
  const old=fields[".askChat"].click();
  prompt.value="seek 2";
  const revised=replace.click();
  assert.equal(queue[1].data.prompt,"seek 2");
  assert.deepEqual([...queue[1].data.sentences],[]);
  queue[1].resolve({message:"current",actions:[{op:"seek",at:2}]});
  await revised;
  queue[0].resolve({message:"old",actions:[{op:"seek",at:1}]});
  await old;
  assert.equal(history.children.filter(item=>item.className==="chatReview").length,1);
  assert(!history.children.some(item=>item.textContent==="old"));
  const review=history.children.at(-1), validating=review.children[1].click();
  assert.equal(queue[2].path,"validate");
  prompt.value="seek 3";
  const last=replace.click();
  assert(review.removed);
  queue[2].resolve({ok:true});
  await validating;
  assert.equal(edits,0);
  queue[3].resolve({message:"third",actions:[]});
  await last;
  assert.equal(history.children.at(-1).textContent,"third");
})().catch(error=>{console.error(error);process.exit(1);});
"""

if __name__ == "__main__":
    unittest.main()
