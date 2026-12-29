"""Loopback speed tool, session persistence, proxy reuse and editor interaction."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL/"scripts"))
import studio
import tool_speedcurve as tool
from ramp import Curve


class SpeedTool(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="speed curve ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root/"project.json"
        self.original = self.root/"dry video.mov"
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                        "testsrc2=s=128x72:r=25:d=3", "-c:v", "libx264", str(self.original)], check=True)
        clip = dict(id="take", path=self.original.name, kind="video", track=1, at=1,
                    offset=.4, speed=2, duration=1, fadeIn=.2, keyframes=[{"t":.5,"x":.3}], tag="keep")
        self.path.write_text(json.dumps(dict(version=2, fps=25, clips=[clip], custom="stay")))
        no_index = patch.object(studio.Project, "queue_scenes")
        no_index.start()
        self.addCleanup(no_index.stop)
        self.session = studio.Project(self.path, self.root)
        self.project = self.session.project

    def execute(self, project, action, **data):
        return tool.handle(self.session, dict(project=project, id="take", action=action, **data))

    def test_edit_cache_save_reopen_and_reset(self):
        dry = self.original.read_bytes()
        info = self.execute(self.project, "controls", position=1.5)
        self.assertEqual((info["cursor"], info["length"], info["offset"]), (1, 2, .4))
        fitted = self.execute(self.project, "fit", points=[[0, 1, 0], [1, 1, .4]], target=1.4)
        self.assertEqual(fitted["duration"], 1.4)
        first = self.execute(self.project, "apply", points=fitted["points"])["project"]
        clip = first["clips"][0]
        self.assertEqual((clip["duration"], clip["offset"], clip["speed"]), (1.4, 0, 1))
        self.assertAlmostEqual(clip["fadeIn"], .28)
        self.assertAlmostEqual(clip["keyframes"][0]["t"], .7)
        state = clip["speedCurve"]
        self.assertEqual(state["original"], self.original.name)
        self.assertEqual((self.root/state["source"]).read_bytes(), dry)
        self.assertEqual(clip["path"], state["rendered"])
        self.assertFalse(Path(clip["path"]).is_absolute())
        with patch.object(tool, "render", side_effect=AssertionError("cache missed")):
            again = self.execute(first, "apply", points=fitted["points"])["project"]
        self.assertEqual(again, first)
        restored = self.execute(first, "reset")["project"]
        self.assertEqual(restored["clips"][0]["path"], self.original.name)
        self.session.save(first)
        self.session = studio.Project(self.path, self.root)
        self.assertNotIn(self.original.name, self.session.assets)
        self.assertEqual(self.execute(first, "controls", position=1.7)["cursor"], 1)
        with patch.object(tool, "render", wraps=tool.render) as render:
            second = self.execute(first, "apply", points=[[0, 10, 0]])["project"]
        self.assertEqual(render.call_args.args[0], self.root/state["source"])
        self.assertEqual(second["clips"][0]["duration"], .2)
        self.assertEqual(second["custom"], "stay")
        reset = self.execute(second, "reset")["project"]["clips"][0]
        self.assertNotIn("speedCurve", reset)
        self.assertEqual((reset["tag"], reset["offset"], reset["speed"]), ("keep", .4, 2))
        self.assertAlmostEqual(reset["keyframes"][0]["t"], .5)
        self.assertEqual((self.root/reset["path"]).read_bytes(), dry)
        self.assertEqual(self.original.read_bytes(), dry)

    def test_eight_times_hold_and_post_hold_color_sound_sync(self):
        from array import array
        source = self.root/"signal.mov"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=128x72:r=25:d=3,"
                        "drawbox=color=red:t=fill:enable='eq(n,26)',drawbox=color=blue:t=fill:enable='eq(n,42)'",
                        "-f", "lavfi", "-i", r"aevalsrc=0.8*eq(n\,80640):s=48000:d=3",
                        "-c:v", "libx264", "-c:a", "pcm_s16le", str(source)], check=True)
        self.session.add(source.name)
        self.project["clips"][0]["path"] = source.name
        edited = self.execute(self.project, "apply", points=[[0, 8, 0], [.64, 8, .2]])["project"]
        clip = edited["clips"][0]
        self.assertEqual(clip["duration"], .44)
        decode = ["ffmpeg", "-v", "error", "-i", str(self.root/clip["path"])]
        rgb = subprocess.check_output(decode+["-vf","scale=2:2", "-pix_fmt","rgb24","-f","rawvideo","-"])
        self.assertEqual([i for i, r in enumerate(rgb[::12]) if r > 160], list(range(2, 8)))
        self.assertEqual([i for i, b in enumerate(rgb[2::12]) if b > 160], [9])
        samples = array("h", subprocess.check_output(decode+["-ac","1","-ar","48000","-f","s16le","-"]))
        self.assertGreater(max(samples), 1000)
        self.assertAlmostEqual(samples.index(max(samples))/48000, 9/25, delta=.002)

    def test_preview_keeps_library_clean_and_promotes_same_bytes(self):
        points = [[0, 1, 0], [1, 1, .2]]
        before = set(self.session.assets)
        preview = self.execute(self.project, "preview", points=points, target=1.2)
        self.assertEqual(preview["duration"], 1.2)
        self.assertEqual(set(self.session.assets), before)
        self.assertFalse(any(self.session.storage.iterdir()))
        expected = self.session.files[preview["src"]].read_bytes()
        with patch.object(tool, "render", side_effect=AssertionError("rendered again")):
            saved = self.execute(self.project, "apply", points=preview["points"])["project"]
        self.assertEqual((self.root/saved["clips"][0]["path"]).read_bytes(), expected)

    def test_bad_input_and_untrusted_metadata(self):
        for bad in ([[0, 0]], [[0, 1, True]], [[0, 1], [1, 21]], [[0, 1], [3, 1]], "../file"):
            with self.assertRaises(ValueError):
                self.execute(self.project, "apply", points=bad)
        with self.assertRaises(ValueError):
            self.execute(self.project, "fit", points=[[0, 1, 1]], target=.4)
        with self.assertRaises(ValueError):
            self.execute(self.project, "apply", path=self.original.name)
        clip = self.project["clips"][0]
        private = self.root/"private.mov"
        private.write_bytes(self.original.read_bytes())
        clip["speedCurve"] = dict(source=private.name, timing={"duration": 1},
                                  points=[[0, 1, 0]], rendered=clip["path"])
        for action in ("apply", "reset", "controls", "fit"):
            with self.assertRaises(ValueError):
                self.execute(self.project, action, points=[[0, 1, 0]])
        self.assertNotIn(private.name, self.session.assets)
        self.assertFalse(any(self.session.storage.iterdir()))

    def test_trimming_across_hold(self):
        curve = Curve([[0, 1, 0], [1, 1, .8], [2, 1, 0]], 2)
        start, length, points = tool.slice_curve(curve, 1.3, 2.3, 1)
        self.assertEqual(start, 1)
        self.assertAlmostEqual(length, .5)
        self.assertAlmostEqual(points[0][2], .5)
        self.assertAlmostEqual(Curve(points, length).ends[-1], 1)
        with self.assertRaises(ValueError):
            tool.slice_curve(curve, 1.2, 1.4, 1)


@unittest.skipUnless(shutil.which("node"), "requires Node for the editor interaction test")
class Editor(unittest.TestCase):
    def test_controls_freeze_and_apply(self):
        subprocess.run(["node", "-e", """
          const assert = require("node:assert/strict");
          const clip = {kind:"video", id:"c", at:0, duration:2};
          let tool, applied, result, closed;
          const fields = new Map();
          function get(name) {
            if (!fields.has(name)) fields.set(name, {select(){}, pause(){}, checkValidity(){return true;},
              get valueAsNumber(){return Number(this.value);}});
            return fields.get(name);
          }
          Object.assign(globalThis, {
            registerTool(item){tool = item;}, pause(){}, snapshot:()=>"saved", current:()=>clip, movable:()=>true,
            project:{fps:25}, position:1, pretty:(x,p=3)=>+x.toFixed(p),
            toolDialog:()=>({querySelector:get, addEventListener(){}, open:true, close(){closed=true;}}),
            importResult:async p=>{result=p;},
            request:async (path, data)=>{
              assert.equal(path,"tool/speedcurve");
              if(data.action==="controls") return {points:[[0,1,0]],cursor:1,length:2,offset:0};
              applied=data;
              return {project:{edited:true}};
            }
          });
          require(process.argv[1]);
          (async()=>{
            assert.equal(tool.id, "speedcurve");
            await tool.run();
            get("[data-freeze]").onclick();
            assert.equal(get("[data-duration]").value,3);
            get("[data-hold]").value=.4;
            get("[data-hold]").onchange();
            assert.equal(get("[data-duration]").value,2.4);
            get("[data-eight]").onclick();
            assert.equal(get("[data-duration]").value, .84);
            await get("[data-apply]").onclick();
            assert.deepEqual(applied.points,[[0,1,0],[1,8,.4]]);
            assert.ok(result.edited && closed);
          })().catch(error=>{console.error(error);process.exitCode=1;});
        """, str(SKILL/"assets/editor/tools/speedcurve.js")], check=True)
