"""Sparse volume and effect curves, including actual PCM samples and exported pixels."""
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image

SKILL = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL/"scripts"))
from compositor import render_video
from mix import mix
from project import validate
from tracks import bus


class Automation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        with wave.open(str(self.root/"stereo levels.wav"), "wb") as file:
            file.setparams((2, 2, 48000, 0, "NONE", ""))
            file.writeframes(struct.pack("<hh", 8000, 4000) * 48000)
        self.clip = dict(id="sound", track=1, path="stereo levels.wav", kind="audio", at=.2,
                         duration=1, volume=0, keyframes=[dict(t=.8, volume=.2),
                         dict(t=.25, x=.2), dict(t=.5, volume=1.5)])

    def test_validation(self):
        for field in ("volume", "strength", "saturation", "contrast", "brightness"):
            for value in (True, -1, float("nan"), 1.01 if field == "strength" else 2.01):
                for props in ({field:value}, {"keyframes":[{"t":.2,field:value}]}):
                    with self.assertRaises(ValueError):
                        validate(dict(version=2, clips=[dict(self.clip, **props)]), self.root)
        self.clip["keyframes"].extend([dict(t=.5, scale=.8), dict(t=.5, volume=.3)])
        p = validate(dict(version=2, clips=[self.clip]), self.root)
        c = p["clips"][0]
        self.assertEqual(c["keyframes"][1], dict(t=.5, scale=.8, volume=.3))
        self.assertEqual((c["strength"], c["saturation"], c["contrast"], c["brightness"]), (1,1,1,1))

    def test_pcm_envelope_with_track_gain_and_fade(self):
        clip = dict(self.clip, fadeOut=.2)
        p = validate(dict(version=2, fps=25, clips=[clip], trackSettings={"1":{"gain":.5}}), self.root)
        out = self.root/"mix.wav"
        self.assertTrue(mix(bus(p), out))
        self.assertEqual(p["clips"][0]["keyframes"][1]["volume"], 1.5)
        with wave.open(str(out), "rb") as file:
            self.assertEqual(file.getnframes(), 57600)
            # Delay, ramp through unrelated position key, peak, decline, hold times fade.
            for instant, level in ((.1,0), (.2,0), (.45,3000), (.7,6000), (1,800), (1.1,400)):
                file.setpos(round(48000*instant))
                left, right = struct.unpack("<hh", file.readframes(1))
                self.assertAlmostEqual(left, level, delta=2)
                self.assertAlmostEqual(right, level/2, delta=2)

    def test_silence_overrides_automation(self):
        title = dict(id="title", track=0, kind="text", text="A", at=0, duration=1)
        p = validate(dict(version=2, clips=[self.clip, title]), self.root)
        for settings in ({"1":{"gain":0}}, {"1":{"mute":True, "solo":True}}, {"0":{"solo":True}}):
            self.assertFalse(mix(bus(dict(p, trackSettings=settings)), self.root/"silent.wav"))
        self.clip.update(volume=1, keyframes=[dict(t=0, volume=0)])
        self.assertFalse(mix(validate(dict(version=2, clips=[self.clip]), self.root), self.root/"silent.wav"))

    @unittest.skipUnless(platform.system() == "Darwin" and shutil.which("swiftc"), "Needs Core Image")
    def test_rendered_effect_strength_and_controls(self):
        Image.new("RGB", (64,64), (220,40,20)).save(self.root/"solid red.png")
        clip = dict(id="layer", track=0, kind="image", path="solid red.png", at=0, duration=10/25,
                    effect="mono", strength=0, keyframes=[
                        dict(t=4/25, strength=1, brightness=1),
                        dict(t=6/25, brightness=0, contrast=1),
                        dict(t=8/25, brightness=1, contrast=0)])
        p = validate(dict(version=2, width=64, height=64, clips=[clip], fps=25), self.root)
        out = self.root/"picture.mp4"
        render_video(p, out)
        raw = subprocess.check_output(["ffmpeg","-v","error","-i",str(out),
                                       "-f","rawvideo","-pix_fmt","rgb24","pipe:1"])

        def pixel(frame):
            index = (frame*64*64 + 32*64 + 32)*3
            return raw[index:index+3]

        self.assertEqual(len(raw), 10*64*64*3)
        self.assertGreater(pixel(0)[0]-pixel(0)[1], 160)
        self.assertAlmostEqual(pixel(2)[0]-pixel(2)[1], 90, delta=12)
        self.assertLess(max(pixel(4))-min(pixel(4)), 5)
        self.assertLess(max(pixel(6)), 5)
        self.assertAlmostEqual(pixel(9)[0], 128, delta=6)

    @unittest.skipUnless(shutil.which("node"), "Needs Node.js")
    def test_editor_sparse_keys_and_preview(self):
        js = SKILL/"assets/editor/tools/automation.js"
        subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
const clip = {kind:"video", at:1, track:1, duration:2, keyframes:[{t:.5, x:.2}]};
const ui = {}, element = () => ({reportValidity:()=>true, classList:{toggle(){}}, append(){}, replaceChildren(){}});
global.window = global;
global.document = {createElement:element};
global.registerTool = x => global.tool = x;
global.toolDialog = () => ({querySelector:key => ui[key] ??= element()});
Object.assign(global, {locked:new Set(), current:()=>clip, pause(){}, isTimed:()=>true,
  asset:()=>({audio:true}), clipTime:()=>.5, pretty:x=>x, transform:()=>({volume:1,strength:1}),
  snapTime:x=>Math.round(x*25)/25, edit:f=>f(), seek:t=>global.position=t, clock:String});
require(process.argv[1]);
assert.equal(automationFilter("blur",{strength:.25},1000),"blur(3px)");
assert.equal(automationFilter("mono",{strength:0},1000),"none");
assert.equal(automationFilter("cool",{strength:.5,brightness:.6},100),
             "hue-rotate(7.5deg) saturate(1.05) brightness(0.6)");
tool.run();
const field = ui['[name="field"]'], amount = ui['[name="amount"]'], time = ui['[name="time"]'];
field.value = "volume"; field.onchange(); amount.value=25; ui["[data-save]"].onclick();
assert.deepEqual(clip.keyframes,[{t:.5,x:.2,volume:.25}]);
field.value = "strength"; field.onchange(); amount.value=0; ui["[data-save]"].onclick();
ui["[data-remove]"].onclick();
assert.deepEqual(clip.keyframes,[{t:.5,x:.2,volume:.25}]);
time.value=.11; time.onchange(); amount.value=35; ui["[data-save]"].onclick();
assert.equal(position,1.12);
assert.deepEqual(clip.keyframes[0],{t:.12,strength:.35});
ui["[data-remove]"].onclick();
assert.deepEqual(clip.keyframes,[{t:.5,x:.2,volume:.25}]);
""", str(js)], check=True)
