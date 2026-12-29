"""Local export presets, estimated payload and encoder smoke tests."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from reel import probe
from timeline import EXPORT_PRESETS, estimate, export_options, render


class ExportSettings(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = dict(version=2, fps=30, width=128, height=96, clips=[
            dict(id="title", kind="text", track=1, text="Hi", fontSize=15, at=0, duration=1)
        ])

    def add_audio(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=r=48000:d=1",
                        str(self.root/"sample sound.wav")], check=True)
        self.project["clips"].append(dict(id="sound", kind="audio", track=0,
                                          path="sample sound.wav", at=0, duration=1))

    def test_preset_options(self):
        for name, defaults in EXPORT_PRESETS.items():
            self.assertEqual(export_options(dict(preset=name)), defaults)
        for override in [{"preset": "missing"}, {"video_kbps": True}, {"audio_kbps": 31},
                         {"video_kbps": 100001}, {"audio_kbps": "50k"}, {"size": "4098x1080"}]:
            with self.assertRaises(ValueError):
                export_options(override)
        with self.assertRaises(ValueError):
            estimate(self.project, self.root)

    def test_cli_and_stream_estimates(self):
        self.add_audio()
        source = self.root/"my edit.json"
        source.write_text(json.dumps(self.project))
        data = json.loads(subprocess.check_output([
            sys.executable, "-B", str(S/"timeline.py"), "estimate", str(source),
            "--preset", "reels", "--video-kbps", "8000", "--start", ".2", "--end", ".7"]))
        self.assertEqual(data["frames"], 15)
        self.assertEqual(data["estimated_bytes"], 512000)
        self.assertEqual((data["width"], data["height"]), (1080, 1920))
        self.project["trackSettings"] = {"0": {"mute": True}}
        muted = estimate(self.project, self.root, preset="preview")
        self.assertEqual(muted["audio_kbps"], 0)
        self.assertEqual(muted["estimated_bytes"], 225000)
        self.assertEqual(muted["width"], 128)

    def test_estimate_follows_mixer_volume_automation(self):
        self.add_audio()
        clip = self.project["clips"][-1]
        clip.update(volume=0, keyframes=[dict(t=.2, volume=1), dict(t=.5, x=.7)])

        def bitrate():
            return estimate(self.project, self.root, video_kbps=4000, audio_kbps=160,
                            start=.4, end=.6)["audio_kbps"]

        self.assertEqual(bitrate(), 160)
        for settings in ({"0": {"mute": True}}, {"0": {"gain": 0}}, {"1": {"solo": True}}):
            self.project["trackSettings"] = settings
            self.assertEqual(bitrate(), 0)
        self.project["trackSettings"] = {}
        clip["keyframes"].append(dict(t=.2, volume=0))
        self.assertEqual(bitrate(), 0)
        clip.update(volume=1, keyframes=[dict(t=0, volume=0)])
        self.assertEqual(bitrate(), 0)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_real_encoders(self):
        self.add_audio()
        self.project["clips"][-1].update(volume=0, keyframes=[dict(t=.2, volume=1)])
        for fmt, codec, audio in [("webm", "vp9", "opus"), ("mp4", "h264", "aac")]:
            result = render(self.project, self.root, self.root/fmt, preset="tiktok", fmt=fmt,
                            size="96x96", video_kbps=350, audio_kbps=64, start=.2, end=.6)
            info = probe(result)
            self.assertEqual((info["codec"], info["audio"], info["width"]), (codec, audio, 96))
            self.assertAlmostEqual(info["duration"], .4, delta=.04)

    @unittest.skipUnless(shutil.which("node"), "Requires Node.js")
    def test_dialog_sends_resolved_selection_and_preset(self):
        script = r"""
const assert = require("node:assert/strict");
const presets = JSON.parse(process.argv[2]);
const initial = {fmt:"mp4", size:"source", video_kbps:8000, audio_kbps:192};
const fields = {}, status = {}, button = {};
let tool, update, sent;
const dialog = {
  querySelector(selector) {
    if (selector === '[role="status"]') return status;
    if (selector === '[data-export]') return button;
    const name = selector.split('"')[1];
    return fields[name] ??= {name, value:initial[name], validity: {valid:true}, get valueAsNumber() {return +this.value;}};
  },
  addEventListener(name, fn) {update = fn;},
  close() {}
};
Object.assign(globalThis, {
  registerTool(fn) {tool = fn;}, toolDialog() {return dialog;},
  project:{fps:25,width:1920,height:1080,clips:[{kind:"audio",track:0}]},
  getRange:() => ({start:1,end:3}), length:() => 5, pause() {}, buttons() {},
  rendering:false, $:() => ({}), exportState() {},
  async request(key, data) {
    if (key === "export-presets") return presets;
    assert.equal(key, "render-options");
    sent = data.options;
  }
});
require(process.argv[1]);
(async () => {
  const clip = project.clips[0];
  Object.assign(clip, {at:0, duration:5, volume:1, keyframes:[{t:0, volume:0}]});
  await tool.run();
  assert.equal(fields.audio_kbps.disabled, true);
  assert.match(status.textContent, /Без звука/);
  clip.volume = 0;
  clip.keyframes = [{t:.2, volume:1}, {t:.5, x:.7}];
  project.trackSettings = {0:{mute:true}};
  await tool.run();
  assert.equal(fields.audio_kbps.disabled, true);
  project.trackSettings = {};
  clip.keyframes.push({t:.2, volume:0});
  await tool.run();
  assert.equal(fields.audio_kbps.disabled, true);
  clip.keyframes.pop();
  await tool.run();
  assert.equal(fields.audio_kbps.disabled, false);
  assert.doesNotMatch(status.textContent, /Без звука/);
  fields.preset = {name:"preset", value:"reels"};
  update({target:fields.preset});
  assert.match(status.textContent, /2\.5 МБ/);
  assert.match(status.textContent, /50 кадр/);
  assert.match(status.textContent, /кадрирование/);
  fields.video_kbps.validity.valid = false;
  update({target:fields.video_kbps});
  assert.equal(button.disabled,true);
  fields.video_kbps.validity.valid = true;
  fields.video_kbps.value = 6000;
  button.onclick();
  assert.deepEqual(sent, {fmt:"mp4", fps:25, size:"1080x1920", start:1, end:3,
                          video_kbps:6000, audio_kbps:192});
})().catch(err => {console.error(err); process.exitCode = 1;});
"""
        subprocess.run(["node", "-e", script, str(S.parent/"assets/editor/tools/exports.js"),
                        json.dumps(EXPORT_PRESETS)], check=True)


if __name__ == "__main__":
    unittest.main()
