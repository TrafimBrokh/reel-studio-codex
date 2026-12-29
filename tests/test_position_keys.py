"""Position controls must leave audio and effect automation independent."""
from pathlib import Path
import shutil
import subprocess
import unittest


EDITOR = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/assets/editor"

# Run the actual inspector callbacks and undo code, without HTTP or a browser.
HARNESS = r"""
const fs = require("node:fs");
const elements = new Map();
const element = id => {
  if (!elements.has(id)) elements.set(id, {
    querySelector: () => ({}), querySelectorAll: () => [], dataset: {},
    getContext: () => ({}), addEventListener() {}
  });
  return elements.get(id);
};
const context = {
  assert: require("node:assert/strict"), window: element("window"),
  document: {getElementById:element, querySelectorAll:() => []},
  fetch: () => new Promise(() => {})
};
const setup = `
  refresh = () => inspector();
  const clip = {kind:"video",path:"shot.mp4",id:"v",track:1,at:1,duration:1};
  project = {fps:25, clips:[clip]};
  selected = clip.id;
  position = 1.4;
`;
const editor = fs.readFileSync("editor.js","utf8");
require("node:vm").runInNewContext(editor + "\n" + setup + fs.readFileSync(0,"utf8"), context);
"""


@unittest.skipUnless(shutil.which("node"), "Needs Node.js for editor logic")
class PositionKeys(unittest.TestCase):
    def run_js(self, test):
        result = subprocess.run(["node", "-e", HARNESS], cwd=EDITOR, input=test,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_position_toggle_preserves_other_channels_and_undo(self):
        self.run_js(r"""
          clip.keyframes=[{t:.4,volume:0,scale:1.5,strength:.3},{t:.8,brightness:.7}];
          const before=snapshot();
          inspector();
          assert.match($("properties").innerHTML,/Удалить/);
          $("key").onclick();
          assert.deepEqual(clip.keyframes,[{t:.4,volume:0,strength:.3},{t:.8,brightness:.7}]);
          assert.doesNotMatch($("properties").innerHTML,/Удалить|data-k=/);
          $("key").onclick();
          assert.equal(clip.keyframes.length,2);
          assert.deepEqual(clip.keyframes[0],{t:.4,volume:0,strength:.3,
            x:.5,y:.5,scale:1,rotation:0,opacity:1});
          travel(undo,redo); travel(undo,redo);
          assert.equal(snapshot(),before);
        """)

    def test_position_only_keys_do_not_activate_volume_automation(self):
        self.run_js(r"""
          clip.keyframes=[{t:.8,scale:1.5}];
          const left=trim(clip,0,.6);
          assert.deepEqual(left.keyframes,[{t:.6,scale:1.375}]);
          inspectChange(clip,"volume",0,.4);
          assert.equal(transform(clip,0).volume,0);
          assert.equal(transform(clip,.9).volume,0);
          assert.deepEqual(clip.keyframes,[{t:.8,scale:1.5}]);
          inspector(); $("key").onclick();
          assert.deepEqual(clip.keyframes[0],{t:.4,x:.5,y:.5,scale:1.25,rotation:0,opacity:1});
          $("key").onclick();
          assert.deepEqual(clip.keyframes,[{t:.8,scale:1.5}]);
        """)

    def test_automated_volume_and_static_position(self):
        self.run_js(r"""
          clip.keyframes=[{t:.8,volume:0},{t:.4,strength:0}];
          inspectChange(clip,"x",.75,.4);
          assert.equal(clip.x,.75);
          inspectChange(clip,"volume",.3,.4);
          assert.deepEqual(clip.keyframes,[{t:.4,strength:0,volume:.3},{t:.8,volume:0}]);
          assert.equal(transform(clip,0).volume,1);
          assert.equal(transform(clip,.4).volume,.3);
          assert.equal(transform(clip,.8).volume,0);
        """)

    def test_preview_orders_and_merges_sparse_keys_without_mutation(self):
        self.run_js(r"""
          clip.volume=1;
          clip.keyframes=[{t:.8,volume:0},{t:.2,volume:1}];
          assert(Math.abs(transform(clip,.4).volume-2/3)<1e-10);
          clip.keyframes.push({t:.8,brightness:0},{t:.8,volume:.25});
          const before=snapshot();
          const tf=transform(clip,.4);
          assert(Math.abs(tf.volume-.75)<1e-10);
          assert.equal(tf.brightness,.5);
          assert.equal(snapshot(),before);
        """)
