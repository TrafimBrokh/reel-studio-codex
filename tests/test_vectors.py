"""Offline geometry, project, cache and editor interactions for vector layers."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SKILL = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL / "scripts"))
import studio
import tool_vectors as vectors


SQUARE = dict(shape="rectangle", closed=True, fill="#12ab34", stroke="#ff0000", width=10,
              points=[[64, 64], [448, 64], [448, 448], [64, 448]])


class Vectors(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="vector space ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = dict(version=2, clips=[], fps=25, width=128, height=256, extra="retained",
                            name="Vector", background="#10141C")
        self.file = self.root / "project.json"
        self.file.write_text(json.dumps(self.project))

    def test_edit_duplicate_save_and_reopen(self):
        session = studio.Project(self.file, self.root)
        reply = vectors.handle(session, dict(project=self.project, vector=SQUARE, at=.03, duration=.41,
                                            path="../outside.png"))
        project = reply["project"]
        self.assertEqual(self.project["clips"], [])
        clip, = project["clips"]
        self.assertEqual((clip["at"], clip["duration"], clip["fit"]), (.04, .4, "contain"))
        original = self.root / clip["path"]
        self.assertEqual(original.parent, session.storage)
        with Image.open(original) as image:
            self.assertEqual(image.size, (1024, 1024))
            self.assertEqual(image.getpixel((1, 1))[3], 0)
            self.assertEqual(image.getpixel((512, 512)), (18, 171, 52, 255))
            self.assertEqual(image.getpixel((128, 512)), (255, 0, 0, 255))
        project["clips"].append(dict(clip, id="copy", track=1))
        clip.update(scale=1.5, keyframes=[dict(t=.2, scale=3)], rotation=45, custom=True)
        edit = vectors.handle(session, dict(project=project, id=reply["id"], vector=dict(SQUARE, fill=None)))
        updated, copy = edit["project"]["clips"]
        self.assertNotEqual(updated["path"], copy["path"])
        self.assertEqual(copy["vector"], SQUARE)
        self.assertEqual(updated, dict(clip, path=updated["path"], vector=dict(SQUARE, fill=None)))
        with Image.open(self.root / updated["path"]) as image:
            self.assertEqual(image.getpixel((512, 512))[3], 0)
        session.check(project)  # Previous timeline remains valid on undo.
        session.save(edit["project"])
        self.assertEqual(studio.Project(self.file, self.root).project, edit["project"])

    def test_open_bezier_has_no_closing_edge(self):
        spec = dict(closed=False, stroke="#FFFFFF", width=8,
                    points=[[64, 384, 64, 384, 64, 128], [448, 384, 448, 128, 448, 384]])
        image = vectors.raster(vectors.clean_vector(spec), 512)
        self.assertEqual(image.getpixel((256, 192))[3], 255)
        self.assertEqual(image.getpixel((256, 384))[3], 0)

    def test_invalid_input_never_writes(self):
        for invalid in [dict(points=[[0, 0]]*129), dict(points=[[0, 0], [1, 1], [1, 1, 2]]),
                        dict(fill="red"), dict(width=False), dict(width=float("nan")),
                        dict(stroke=None, closed=False), dict(points=[[513, 0]]*3)]:
            with self.assertRaises(ValueError):
                vectors.compose(self.project, dict(SQUARE, **invalid), self.root, self.root)
        with self.assertRaises(ValueError):
            vectors.compose(self.project, SQUARE, self.root, self.root, clip_id="missing")
        self.assertFalse(list(self.root.glob("*.png")))

    def test_cli_rebases_existing_assets(self):
        Image.new("RGB", (16, 16)).save(self.root / "still image.png")
        self.project["clips"].append(dict(kind="image", path="still image.png", id="a", track=2,
                                           at=0, duration=3))
        self.file.write_text(json.dumps(self.project))
        spec = self.root / "path.json"
        spec.write_text(json.dumps(SQUARE))
        out = self.root / "new edit" / "new.json"
        cmd = [sys.executable, "-B", vectors.__file__, self.file, spec, "--out", out]
        subprocess.run(cmd, check=True, capture_output=True, cwd=self.root)
        result = json.loads(out.read_text())
        self.assertEqual(result["clips"][0]["path"], "../still image.png")
        self.assertEqual(result["clips"][1]["track"], 3)
        self.assertEqual(result["extra"], "retained")
        self.assertNotEqual(subprocess.run(cmd, capture_output=True, cwd=self.root).returncode, 0)
        self.assertEqual(json.loads(out.read_text()), result)

    @unittest.skipUnless(shutil.which("node"), "Node is optional")
    def test_dialog_edit_handles_undo_reopen_and_lock(self):
        # Drive the actual handlers with a small DOM stub. No network or browser required.
        script = r"""
const assert = require("node:assert/strict");
let tool, ui, box, project={clips:[]}, selected, position=1, sent, warning;
const registerTool=t=>tool=t, pause=()=>{}, nextLayer=()=>0, locked=new Set(), length=()=>3;
const current=()=>project.clips.find(c=>c.id===selected), toast=m=>warning=m;
const snapshot=()=>JSON.stringify(project), choose=id=>selected=id, seek=t=>position=t, snapTime=t=>t;
const request=async (url,body)=>{
  assert.equal(url,"tool/vectors");
  sent=JSON.parse(JSON.stringify(body));
  return {id:"v",project:{clips:[{id:"v",kind:"image",vector:sent.vector,track:0,at:1,duration:2}]}};
};
const importResult=async state=>project=state;
function toolDialog(title,html) {
  ui={};
  for (const [,v] of html.matchAll(/data-v="(\w+)"/g)) {
    ui[v]={dataset:{v},style:{},classList:{toggle(){}},setAttribute(){},click(){this.onclick();}};
  }
  ui.board.getContext=()=>new Proxy({}, {get:()=>()=>{}});
  ui.board.getBoundingClientRect=()=>({left:0,top:0,width:512,height:512});
  ui.board.setPointerCapture=()=>{};
  return box={open:true,querySelectorAll:()=>Object.values(ui),close(){this.open=false;}};
}
require(process.argv[1]);
(async()=>{
  tool.run();
  ui.shape.value="ellipse";
  ui.shape.onchange();
  ui.insert.click();
  const move=(x,y)=>({clientX:x,clientY:y,pointerId:1,button:0});
  ui.board.onpointerdown(move(256,64));
  ui.board.onpointermove(move(266,74));
  ui.board.onlostpointercapture(move(266,74));
  ui.board.onpointerdown(move(160,74));
  ui.board.onpointermove(move(145,90));
  ui.board.onlostpointercapture(move(145,90));
  ui.remove.click();
  ui.undo.click();
  await ui.apply.onclick();
  assert.equal(sent.vector.points.length,5);
  assert.deepEqual(sent.vector.points[0],[266,74,145,90,319,74]);
  assert.equal(sent.duration,2);
  assert.equal(selected,"v");
  tool.run();
  ui.fill.value="#ffffff";
  ui.fill.onchange();
  assert.equal(current().vector.fill,"#80ebc6");
  await ui.apply.onclick();
  assert.equal(sent.id,"v");
  assert.equal(current().vector.fill,"#ffffff");
  locked.add(0);
  tool.run();
  assert.ok(warning);
})().catch(err=>{console.error(err);process.exitCode=1;});
"""
        subprocess.run(["node", "-e", script, str(SKILL/"assets/editor/tools/vectors.js")],
                       check=True, cwd=self.root, timeout=10)


if __name__ == "__main__":
    unittest.main()
