"""Desktop reference matching, using synthetic video and offline chat hooks."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import studio
import tool_references


class ReferenceTool(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="tool reference ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        Image.new("RGB", (128, 128), "orange").save(self.root/"image.png")
        self.edit = dict(version=2, fps=25, clips=[
            dict(id="a", track=0, kind="image", path="image.png", at=0, duration=1),
            dict(id="b", track=0, kind="image", path="image.png", at=1, duration=1),
            dict(id="t", track=1, kind="text", text="New", at=0, duration=2)])
        project = self.root/"edit.json"
        project.write_text(json.dumps(self.edit))
        self.video = self.root/"sample video.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=gray:s=128x128:r=24:d=2,fade=out:st=0.7:d=0.25,"
                        "fade=in:st=1:d=0.25", "-threads", "1", str(self.video)], check=True)
        self.session = studio.Project(project, self.root, assets=[self.video])
        self.data = dict(project=self.edit, path=self.video.name, mode="text", start=1)

    def test_isolated_title_preview_and_transfer(self):
        style = dict(titleStyle=dict(family="Georgia", bold=True, shadow=.1, outline=.02),
                     textBox=[.5, .6, .05], textRGB=[255, 255, 255], at=1)
        with patch("stylematch.inspect_style", return_value=style) as scan:
            report = tool_references.handle(self.session, dict(self.data, start=.5, end=1.5))
            self.assertEqual(scan.call_args.kwargs["span"], (.5, 1.5))
            self.assertNotIn("project", report)
            response = tool_references.handle(self.session, dict(self.data, ids=["t"]))
        title = response["project"]["clips"][2]
        self.assertEqual((title["text"], title["y"], title["duration"]), ("New", .6, 2))
        self.assertEqual(response["touched"], ["t"])
        self.assertNotIn("titleStyle", self.edit["clips"][2])

    def test_transition_from_registered_media(self):
        # A visible white flash between two mid-gray shots.
        video = self.root/"flash.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=gray:s=128x128:r=24:d=2,drawbox=w=iw:h=ih:color=white:t=fill:"
                        "enable='between(t,0.93,1.08)'", "-threads", "1", str(video)], check=True)
        self.session.add(video.name)
        response = tool_references.handle(self.session, dict(self.data, path=video.name,
                                                              ids=["b"], mode="transition"))
        self.assertEqual(response["detail"]["transition"]["kind"], "flash")
        edited = response["project"]["clips"]
        self.assertEqual(edited[0]["keyframes"][-1]["brightness"], 2)
        self.assertEqual(edited[1]["keyframes"][0]["brightness"], 2)
        self.assertEqual(edited[2], self.edit["clips"][2])

    def test_rejects_unknown_file_target_or_time(self):
        with patch("stylematch.probe") as probe:
            for bad in (dict(path="../x.mp4"), dict(path="image.png"), dict(ids=["missing"]),
                        dict(start=-1), dict(start=float("nan")), dict(end=3), dict(end=.9)):
                with self.assertRaises(ValueError):
                    tool_references.handle(self.session, dict(self.data, **bad))
            probe.assert_not_called()

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_local_chat_proposal(self):
        script = S.parent/"assets/editor/tools/references.js"
        js = r"""
const assert = require("node:assert/strict");
global.window = global;
global.document = {addEventListener(){}};
global.registerTool = tool => assert.equal(tool.id, "references");
global.assets = [{kind:"video",path:"video.mp4"}];
global.locked = new Set([1]);
let body;
global.request = async (path, data) => {
  assert.equal(path,"tool/references");
  body=data;
  return {project:data.project,touched:data.ids,
          detail:{at:3,titleStyle:{family:"Arial",outline:.05},x:.5,y:.6,fontSize:32,color:"#ffffff"}};
};
require(process.argv[1]);
const project = {clips:[
  {id:"caption",at:0,track:0,kind:"text",duration:2},
  {id:"locked",at:0,track:1,kind:"text",duration:3}]};
(async()=>{
  assert.equal(await reelReferencePlan({text:"Пометь начало"}), null);
  const plan=await reelReferencePlan({project,selected:"caption",position:1,text:"Возьми стиль файла 1 с 2 до 4"});
  assert.equal(plan.active,"caption");assert.deepEqual(body.ids,["caption"]);
  assert.equal(body.start,2);assert.equal(body.end,4);
  await reelReferencePlan({project,selected:"caption",position:1,text:"Стиль файла 1 на 0:02,5"});
  assert.equal(body.start,2.5);
  await assert.rejects(reelReferencePlan({project,text:"Стиль файла 2 на 1"}));
})().catch(err=>{console.error(err); process.exitCode=1;});
"""
        subprocess.run(["node", "-e", js, str(script)], check=True)


if __name__ == "__main__":
    unittest.main()
