"""Editor round trip using only a synthetic MP4 and a tiny in-memory .cube."""
import base64
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SKILL = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL/"scripts"))
import grade
import studio
import tool_grade

GREEN = ('\ufeffTITLE "Test look"\r\n# green\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n'
         'LUT_3D_SIZE 2\n' + '0 1 0 # sample\n'*8)


class EditorGrade(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="edit grade ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_bad_luts_and_paths(self):
        lut = self.root/"input.cube"
        for invalid in ("", "LUT_1D_SIZE 2\n0 0 0\n1 1 1", "LUT_3D_SIZE 129\n",
                        GREEN.replace("0 1 0", "nan 1 0"), GREEN + "0 0 0\n",
                        GREEN.replace("DOMAIN_MAX 1", "DOMAIN_MAX 0"), GREEN[:-20]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                lut.write_text(invalid)
                grade.prepare_cube(lut, self.root/"checked.cube")
            (self.root/"checked.cube").unlink(missing_ok=True)
        for obj in ["saved", "../dir.cube", {"name":"../dir.cube", "text":GREEN},
                    {"name":"ok.cube", "text":""}, {"name":"input.mov", "text":GREEN}]:
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                tool_grade.stage_lut(obj, None, None, lut)

    @unittest.skipUnless(shutil.which("node"), "requires Node for editor events")
    def test_editor_events(self):
        subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
const limits = JSON.parse(process.argv[2]);
const project = {fps:25, clips:[{id:"one",kind:"video",track:1,at:1,duration:.32}]};
const locked = new Set(), current = () => project.clips[0], snapshot = () => JSON.stringify(project);
const position = 1.12, pause = () => {}, toast = () => {}, clock = String, clamp = (x,a,b) => Math.min(b,Math.max(a,x));
const elements = {}, get = s => elements[s] ??= {closest:()=>({querySelector:get}), get valueAsNumber(){return +this.value;}};
let tool, applied, last;
const registerTool = t => { tool = t; };
const toolDialog = (title, html) => {
    assert.match(html, /accept=".cube"/);
    assert.match(html, /name="frame"[^>]+value="3"/);
    get('[name="frame"]').value = 3;
    return {style:{}, open:true, close(){}, querySelector:get};
};
const request = async (path, data) => {
    assert.equal(path, "tool/grade");
    last = data;
    if (data.action === "inspect") return {limits, presets:{neutral:{}}, settings:{}};
    assert.equal(data.time, .12);
    return data.action === "apply" ? {project:"updated"} : {image:"proof"};
};
const importResult = async p => { applied = p; };
eval(require("node:fs").readFileSync(process.argv[1],"utf8"));
(async () => {
    await tool.run();
    assert.equal(get("img").src, "proof");
    const file = get('[name="cube"]');
    file.files=[{name:"look.cube",size:100,text:async()=>"table"}];
    await file.onchange();
    assert.equal(last.cube.text,"table");
    get('[name="lut_mix"]').value=.4;
    get("fieldset").oninput();
    assert.equal(get("[data-apply]").disabled,true);
    await get("[data-preview]").onclick();
    await get("[data-apply]").onclick();
    assert.equal(last.settings.lut_mix,.4);
    assert.equal(applied,"updated");
})().catch(err=>{console.error(err); process.exitCode = 1;});
""", str(SKILL / "assets/editor/tools/grade.js"), json.dumps(grade.LIMITS)], check=True)

    def test_preview_apply_reopen_adjust_restore(self):
        source = self.root/"gray take.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=gray:s=96x64:r=25:d=0.6", "-f", "lavfi", "-i",
                        "anullsrc=d=0.6", "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)
        original = source.read_bytes()
        clip = dict(id="one", track=1, kind="video", path=source.name, at=1,
                    duration=.32, offset=.04, speed=1.5, keyframes=[dict(t=.08, opacity=.6)])
        project = dict(version=2, fps=25, clips=[clip, dict(clip, id="two", at=3)], extra="keep")
        file = self.root/"my project.json"
        file.write_text(json.dumps(project))
        session = studio.Project(file, self.root)

        def call(action, **kw):
            return tool_grade.handle(session, dict(action=action, project=project, id="one", **kw))

        self.assertFalse(call("inspect")["graded"])
        for bad in [{"settings":{"lut":"../secret.cube"}}, {"cube":"saved"}, {"settings":{"lut_mix":2}}]:
            with self.assertRaises(ValueError):
                call("apply", **bad)
        cube = dict(name="new look.CUBE", text=GREEN)
        settings = dict(preset="neutral", lut_mix=.5)
        image = call("preview", time=.12, settings=settings, cube=cube)["image"]
        with Image.open(io.BytesIO(base64.b64decode(image.split(",")[1]))) as frame:
            before, after = frame.getpixel((40, 30)), frame.getpixel((140, 30))
            self.assertAlmostEqual(after[0], before[0]/2, delta=4)
            self.assertAlmostEqual(after[1], (255 + before[1])/2, delta=4)
        self.assertEqual(list(session.storage.iterdir()), [])
        initial = project
        project = call("apply", settings=settings, cube=cube)["project"]
        path = project["clips"][0]["path"]
        self.assertFalse(Path(path).is_absolute())
        self.assertTrue(session.assets[path]["audio"])
        self.assertEqual(project, dict(initial, clips=[dict(clip, path=path), initial["clips"][1]]))
        session.save(project)
        session = studio.Project(file, self.root)
        info = call("inspect")
        self.assertEqual(info["settings"], settings)
        self.assertEqual(info["lut"], cube["name"])
        image = call("preview", time=.12, settings={"lut_mix":1}, cube="saved")["image"]
        with Image.open(io.BytesIO(base64.b64decode(image.split(",")[1]))) as frame:
            self.assertAlmostEqual(frame.getpixel((40, 30))[0], before[0], delta=2)
            self.assertGreater(frame.getpixel((140, 30))[1], 245)
        project = call("apply", settings={"exposure":1})["project"]
        self.assertNotEqual(path, project["clips"][0]["path"])
        self.assertIsNone(call("inspect")["lut"])
        self.assertEqual(call("restore")["project"], initial)
        self.assertEqual(source.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
