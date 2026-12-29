"""Exercise both ripple dialogs with the desktop editor's trim and undo logic."""
from pathlib import Path
import shutil
import subprocess
import unittest


EDITOR = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/assets/editor"

# Keep DOM rendering and HTTP idle. Run the actual registered callbacks.
HARNESS = r"""
const fs = require("node:fs");
const stub = {querySelector: () => ({}), getContext: () => ({}), addEventListener() {}};
const context = {
    assert: require("node:assert/strict"), crypto: require("node:crypto").webcrypto,
    document: {getElementById: () => stub, querySelectorAll: () => []},
    window: stub, fetch: () => new Promise(() => {})
};
const editor = fs.readFileSync("editor.js","utf8");
const tool = fs.readFileSync("tools/ripple.js","utf8");
const setup = `
{
    refresh = () => {};
    const commands = {};
    let range = null, fields, submit, message, closed;
    const registerTool = t => commands[t.id] = t.run;
    const getRange = () => range;
    const clearRange = () => range = null;
    const toolDialog = (title, html) => {
        fields = {};
        for (const [, name] of html.matchAll(/name="([a-z]+)"/g)) fields[name] = {value: "0"};
        const form = {elements: fields};
        message = {};
        closed = false;
        submit = () => form.onsubmit({preventDefault() {}});
        return {querySelector: s => s === "form" ? form : message, close: () => closed = true};
    };
    const text = (id, at, duration, track = 0) => ({id, text: id, at, duration, track, kind:"text"});
    const rows = () => project.clips.map(c => [c.id,c.at,c.duration]);
`;
const test = fs.readFileSync(0, "utf8");
require("node:vm").runInNewContext(editor + "\n" + setup + tool + "\n" + test + "\n}", context);
"""


@unittest.skipUnless(shutil.which("node"), "Node.js for desktop editor logic")
class RippleTests(unittest.TestCase):
    def run_js(self, test):
        result = subprocess.run(["node", "-e", HARNESS], cwd=EDITOR, input=test,
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_insert_and_undo(self):
        self.run_js(r"""
            assets = [{name:"A B.mp4", path:"A B.mp4", duration:1.75, kind:"video"}];
            const baseClip = {...text("title",0,4), x:0, fadeIn:.4, fadeOut:.3,
                keyframes:[{t:2, y:.2}, {t:4, x:1}]};
            project = {fps:24, clips:[baseClip,text("fixed",1,3,2),text("next",2,3,1)],
                markers:[{at:2,label:"move"}]};
            position = 2; locked.add(2); selected = "title";
            const before = snapshot();
            commands["ripple-insert"]();
            fields.source.value = "0"; fields.source.onchange();
            assert.equal(+fields.duration.value, 1.75);
            fields.track.value = "1";
            submit();
            assert(closed, message.textContent);
            const [head,tail,fixed,next,added] = project.clips;
            assert.notEqual(head.id,tail.id);
            assert.deepEqual(rows(), [["title",0,2],[tail.id,3.75,2],["fixed",1,3],
                ["next",3.75,3],[added.id,2,1.75]]);
            assert.equal(added.path,"A B.mp4");
            assert.equal(added.track,1);
            assert.equal(selected,added.id);
            assert.equal(project.markers[0].at,3.75);
            assert.deepEqual([head.fadeIn,head.fadeOut,tail.fadeIn,tail.fadeOut],[.4,0,0,.3]);
            assert.deepEqual(head.keyframes,[{t:2,y:.2,x:.5}]);
            assert.equal(transform(head,1).x,.25);
            assert.equal(transform(tail,1).x,.75);
            assert.equal(transform(tail,0).y,.2);
            const after = snapshot();
            assert.equal(undo.length,1);
            travel(undo,redo); assert.equal(snapshot(),before); assert.equal(selected,"title");
            travel(redo,undo); assert.equal(snapshot(),after);
        """)

    def test_delete_range_intersections_and_markers(self):
        self.run_js(r"""
            const bed = {kind:"audio", path:"music.wav", at:0, duration:7, id:"bed",
                track:1, offset:1, speed:1.5, role:"bed"};
            project = {fps:25, clips:[text("left",0,3), text("right",3,3), bed,
                text("inside",2,2,2), text("later",4,1,3), text("locked",1,5,4)],
                markers:[1,2,3,4,5].map(at => ({at,label:String(at)}))};
            range = {start:2,end:4}; selected = "inside"; locked.add(4);
            commands["ripple-delete"](); submit();
            assert(closed,message.textContent);
            const tail = project.clips[3];
            assert.deepEqual(rows(), [["left",0,2],["right",2,2],["bed",0,2],
                [tail.id,2,3],["later",2,1],["locked",1,5]]);
            assert.equal(tail.offset,7); assert.equal(tail.role,"bed");
            assert.deepEqual(project.markers.map(m => [m.label,m.at]), [["1",1],["4",2],["5",3]]);
            assert.equal(selected,null); assert.equal(range,null); assert.equal(position,2);
            assert.equal(undo.length,1);
        """)

    def test_delete_only_extends_animated_channels(self):
        self.run_js(r"""
            const shot = {kind:"video", path:"shot.mov", id:"shot", at:0, duration:4, track:0,
                keyframes:[{t:4,volume:.5}, {t:1,x:.25}, {t:4,brightness:1.5}, {t:4,volume:0}]};
            project = {fps:30, clips:[shot]};
            range = {start:2,end:3};
            commands["ripple-delete"](); submit();
            assert(closed,message.textContent);
            const [head,tail] = project.clips;
            assert.deepEqual(head.keyframes,[{t:1,x:.25},{t:2,volume:.5,brightness:1.25}]);
            assert.deepEqual(tail.keyframes,[{t:1,volume:0,brightness:1.5}]);
            assert.equal(transform(tail,0).volume,.25);
            assert.equal(transform(tail,0).brightness,1.375);
            inspectChange(head,"contrast",1.5,.5);
            assert.equal(transform(head,0).contrast,1.5);
            assert.equal(transform(head,2).contrast,1.5);
        """)

    def test_selected_clip_and_one_frame_gap(self):
        self.run_js(r"""
            project = {fps:60, clips:[text("a",0,.1),text("b",.1,.2),text("c",.3,.1)]};
            selected = "b";
            commands["ripple-delete"](); submit();
            assert.deepEqual(rows(), [["a",0,.1],["c",.1,.1]]);
            commands["ripple-insert"]();
            fields.source.value = "-1"; fields.duration.value = "0.017"; submit();
            assert.deepEqual(rows(), [["a",0,.1],["c",7/60,.1]]);
            assert(!("markers" in project));
        """)

    def test_invalid_insert_is_atomic(self):
        self.run_js(r"""
            assets = [{kind:"audio", path:"a.wav", name:"a.wav", duration:.5}];
            project = {fps:30, clips:[text("a",0,2)], markers:[{at:1,label:"a"}]};
            const before = snapshot();
            locked.add(1);
            commands["ripple-insert"]();
            for (const [source, track, duration] of [[0,1,.5], [0,0,1], [-1,0,0], [-1,0,.001]]) {
                fields.source.value = source; fields.track.value = track; fields.duration.value = duration;
                submit();
                assert(!closed && message.textContent);
                assert.equal(snapshot(),before); assert.equal(undo.length,0);
            }
            position = 2; commands["ripple-insert"]();
            fields.source.value = "-1"; fields.duration.value = 1; submit();
            assert(!closed && message.textContent);
            assert.equal(snapshot(),before); assert.equal(undo.length,0);
        """)


if __name__ == "__main__":
    unittest.main()
