"""Group operations, speech search, allowlisted plans and editor undo boundaries."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL / "scripts"))
import tool_chat


class TimelineChat(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, REEL_CHAT_MODEL="")
        env.start()
        self.addCleanup(env.stop)
        self.path = "private clip.mov"
        self.session = SimpleNamespace(assets={self.path: dict(duration=30, kind="video", audio=True)},
            scenes=[dict(path=self.path, start=3, end=5, speech="new phrase", actions=["running"],
                         words=[dict(start=3, end=4, text="new"), dict(start=4, end=4.5, text="phrase")]),
                    dict(path=self.path, start=10, end=12, ocr="sale", labels=["coffee"])])
        self.project = dict(version=2, fps=25, trackSettings={"0": {"gain": .7}}, metadata={"keep": True},
            clips=[dict(id="a", track=0, kind="video", path=self.path, at=1, duration=4, offset=2, speed=2, scale=.5),
                   dict(id="b", track=0, kind="video", path=self.path, at=6, duration=2),
                   dict(id="c", track=1, kind="text", text="New subtitle", at=0, duration=3, caption=True)])

    def ask(self, prompt, **kwargs):
        return tool_chat.handle(self.session, dict(project=self.project, prompt=prompt, selected="a", position=1.5, **kwargs))

    def test_exact_commands(self):
        before = copy.deepcopy(self.project)
        for text, action in [
            ("Сдвинь клипы 1, 2 на -0,5с", dict(op="shift", clips=[1, 2], by=-.5)),
            ("move 1,2 to 2.5 seconds", dict(op="move", clips=[1, 2], at=2.5)),
            ("перемести на дорожку 3", dict(op="track", clips=[1], track=3)),
            ("trim from 0.1 to 2s", dict(op="trim", clips=[1], start=.1, end=2)),
            ("порядок 2,1", dict(op="reorder", clips=[2, 1])),
            ("swap tracks 1 and 2", dict(op="swap", first=1, second=2)),
            ("Set the volume to 40%.", dict(op="set", field="volume", value=.4))]:
            with self.subTest(text):
                self.assertEqual(self.ask(text)["actions"], [action])
        self.assertEqual(self.ask("выбери дорожку 1")["selection"], [1, 2])
        self.assertEqual(self.ask("select clips 1, 3")["selection"], [1, 3])
        self.assertEqual(self.project, before)

    def test_group_scope(self):
        changes = self.ask("zoom in", selection=[1, 2])["actions"]
        self.assertEqual([(a["clips"], a["value"]) for a in changes], [([1], .6), ([2], 1.2)])
        self.assertEqual(self.ask("mute", selection=[1, 2])["actions"], [dict(op="mute", clips=[1, 2])])
        for prompt in ("mute", "trim from 0 to 4", "shift by -2s", "move 3 to track 33",
                       "перемести 9 на 2", "reorder 1,1", "add scene 32", "delete all"):
            with self.subTest(prompt):
                self.assertFalse(self.ask(prompt, selection=[1, 3])["actions"])
        self.assertFalse(self.ask("mute", selection=[1, 2], range={"start": 2, "end": 3})["actions"])
        self.assertFalse(self.ask("shift by 2", range={"start": 2, "end": 3})["actions"])

    def test_index_and_captions(self):
        self.assertIn("Scene 2", self.ask("find coffee")["message"])
        self.assertIn("Сцена 2", self.ask("найди sale")["message"])
        self.assertIn("Scene 1", self.ask("find running")["message"])
        self.assertIn("#3", self.ask("find speech subtitle")["message"])
        self.assertIn("#1 @ 1.500", self.ask("find speech new phrase")["message"])
        media = self.ask("добавь сцену 2 на 3с на дорожку 1")["actions"][0]
        self.assertEqual((media["track"], media["at"], media["media"]["offset"]), (1, 3, 10))
        self.assertEqual(self.ask("add asset 1")["actions"][0]["media"]["duration"], 30)

    @patch.dict(os.environ, REEL_CHAT_MODEL="local")
    @patch.object(tool_chat, "_post")
    def test_model_and_invalid_batches(self, post):
        def plan(a):
            batch = dict(message="Preview", actions=[dict(op="set", clips=[3], field="text", value="Intro"), a])
            post.side_effect = [{}, dict(message=dict(content=json.dumps(batch)))]
            return self.ask("Revise the edit")["actions"]
        self.assertEqual(plan(dict(op="track", clips=[1, 2], track=4))[1]["track"], 4)
        payload = post.call_args_list[-1].args[1]["messages"][1]["content"]
        self.assertNotIn(self.path, payload)
        context = json.loads(payload)["context"]
        self.assertEqual(context["timeline"][2]["text"], "New subtitle")
        self.assertEqual(context["scenes"][0]["speech"], "new phrase")
        self.assertEqual(context["scenes"][0]["words"][1]["end"], 4.5)
        for bad in (dict(op="delete", clips=[1]), dict(op="move", clips=[True], at=3),
                    dict(op="shift", clips=[99], by=2), dict(op="set", clips=[1], field="path", value="x"),
                    dict(op="add", source="scene", index=2, at=0, path="evil.mp4")):
            self.assertEqual(plan(bad), [])

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_browser_plans(self):
        editor = SKILL / "assets/editor"
        planner = (editor / "tools/chat.js").read_text().split("function planChanges(", 1)[1].split("function capture(", 1)[0]
        trim = (editor / "editor.js").read_text().split("function trim(", 1)[1].split('$("split").onclick', 1)[0]
        program = """
const assert=require("node:assert/strict"), project=""" + json.dumps(self.project) + """;
const assets=[{kind:"video",path:"private clip.mov"}],selected="a",position=1.5,locked=new Set();
let span=null,n=0;
const getRange=()=>span,snapTime=t=>Math.round(t*25)/25,uid=()=>"c"+(++n),isTimed=c=>c.kind==="video";
const names={scale:"scale",volume:"volume"},clamp=(n,a,b)=>Math.max(a,Math.min(n,b));
function trim(""" + trim + """
function planChanges(""" + planner + """
const before=JSON.stringify(project), run=action=>planChanges([action]).data;
const moved=run({op:"move",clips:[1,2],at:3});
assert.deepEqual(moved.clips.map(c=>c.at),[3,8,0]);
const swapped=run({op:"swap",first:1,second:2});
assert.equal(swapped.trackSettings[1].gain,.7);
assert.deepEqual(swapped.clips.map(c=>c.track),[1,1,0]);
const trimmed=run({op:"trim",clips:[1],start:.52,end:2}).clips[0];
assert.deepEqual([trimmed.at,trimmed.duration,trimmed.offset],[1.52,1.48,3.04]);
assert.deepEqual(run({op:"reorder",clips:[2,1]}).clips.map(c=>c.at),[4,1,0]);
assert.equal(run({op:"add",at:1,media:{kind:"video",path:assets[0].path,duration:2}}).clips[3].track,2);
locked.add(2);
assert.throws(()=>run({op:"track",clips:[1,2],track:3}));
locked.add(0);
assert.throws(()=>run({op:"swap",first:1,second:2}));
locked.clear();
span={start:2,end:7};
const result=run({op:"mute",clips:[1,2]});
assert.deepEqual(result.clips.filter(c=>c.volume===0).map(c=>c.duration),[3,1]);
assert.equal(result.metadata.keep,true);
assert.equal(JSON.stringify(project),before);
"""
        subprocess.run(["node", "-e", program], check=True)


if __name__ == "__main__":
    unittest.main()
