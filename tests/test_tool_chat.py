"""Offline editor chat planning and local-model boundary tests."""
import base64
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import tool_chat


class Chat(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, REEL_CHAT_MODEL="")
        env.start()
        self.addCleanup(env.stop)
        http = patch.object(tool_chat.http.client, "HTTPConnection")
        self.connect = http.start()
        self.addCleanup(http.stop)
        self.clip = dict(id="c", at=1, duration=5, track=0, kind="video", path="private clip.mov", scale=1.5)
        self.data = dict(project=dict(version=2, fps=25, clips=[self.clip]), position=2, selected="c")

    def ask(self, prompt, **kwargs):
        return tool_chat.handle(None, dict(self.data, prompt=prompt, **kwargs))

    def test_rules(self):
        before = copy.deepcopy(self.data)
        for cmd, expected in [
            ("ПРИБЛИЗЬ на 20%", dict(op="set", field="scale", value=1.8)),
            ("масштаб 120%", dict(op="set", field="scale", value=1.2)),
            ("сделай тише", dict(op="set", field="volume", value=.8)),
            ("Set volume to 40%", dict(op="set", field="volume", value=.4)),
            ("замедли в 2 раза", dict(op="set", field="speed", value=.5)),
            ("speed 1,5x", dict(op="set", field="speed", value=1.5)),
            ("rotation -20°", dict(op="set", field="rotation", value=-20)),
            ("сделай ч/б", dict(op="set", field="effect", value="mono")),
            ("выключи звук", dict(op="mute")), ("разрежь здесь", dict(op="split")),
            ("delete clip", dict(op="delete")), ("seek to 00:02.5", dict(op="seek", at=2.5)),
            ("добавь титр «Delete Clip»", dict(op="title", text="Delete Clip")),
            ("Add text «Intro»", dict(op="title", text="Intro")),
            ("marker Intro", dict(op="marker", text="Intro")),
        ]:
            with self.subTest(cmd):
                self.assertEqual(self.ask(cmd)["actions"], [expected])
        self.assertEqual(self.data, before)
        self.connect.assert_not_called()

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for editor tests")
    def test_split_only_fades_the_outer_edges(self):
        editor = Path(tool_chat.__file__).resolve().parents[1] / "assets/editor"
        trim = (editor / "editor.js").read_text().split("function trim(", 1)[1].split('$("split").onclick', 1)[0]
        planner = (editor / "tools/chat.js").read_text().split("function planChanges(", 1)[1].split("function capture(", 1)[0]
        self.clip.update(fadeIn=.3, fadeOut=.4)
        program = """
const {project, selected, position} = """ + json.dumps(self.data) + """;
const getRange=()=>null,locked=new Set(),clipTime=c=>position-c.at,uid=()=>"r",isTimed=()=>true;
function trim(""" + trim + """
function planChanges(""" + planner + """
console.log(JSON.stringify(planChanges([{op:"split"}])));
"""
        result = json.loads(subprocess.check_output(["node", "-e", program]))
        left, right = result["data"]["clips"]
        self.assertEqual((left["fadeIn"], left["fadeOut"], right["fadeIn"], right["fadeOut"]), (.3, 0, 0, .4))
        self.assertEqual((left["duration"], right["offset"], right["duration"], result["active"]), (1, 1, 4, "r"))

    def test_scope_and_type(self):
        self.assertIn("1–3", self.ask("Что выделено?", range=dict(start=0, end=3))["message"])
        self.assertFalse(self.ask("delete", range=dict(start=0, end=1))["actions"])
        self.assertFalse(self.ask("split", range=dict(start=1, end=2.01))["actions"])
        self.assertFalse(self.ask("mute", selected=None)["actions"])
        self.assertTrue(self.ask("title Intro", selected=None)["actions"])
        self.assertFalse(self.ask("text New")["actions"])
        for prompt in ("volume 201%", "скорость 0", "go to 7", "what if I delete clip?", "delete everything"):
            reply = self.ask(prompt)
            self.assertTrue(reply["message"])
            self.assertEqual(reply["actions"], [])
        self.clip.update(kind="text", text="Old")
        self.assertEqual(self.ask("цвет #FFFEEE")["actions"][0]["value"], "#fffeee")
        self.assertEqual(self.ask("font size 42px")["actions"][0]["field"], "fontSize")
        self.assertFalse(self.ask("mute")["actions"])
        with self.assertRaises(ValueError):
            self.ask("delete", range=dict(start=4, end=3))

    def prepare(self, plan):
        os.environ["REEL_CHAT_MODEL"] = "local-vision:3b"
        responses = [dict(capabilities=["vision"]), dict(message=dict(content=json.dumps(plan)))]
        self.connect.return_value.getresponse.side_effect = [
            SimpleNamespace(status=200, read=lambda n, data=x: json.dumps(data).encode()) for x in responses]

    def test_model_scope_vision_and_history(self):
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), "orange").save(buf, "JPEG")
        jpeg = base64.b64encode(buf.getvalue()).decode()
        plan = dict(message="Try a cooler tone.", actions=[dict(op="set", field="effect", value="cool")])
        self.prepare(plan)
        result = self.ask("Balance the tones", range=dict(start=0, end=3.003),
                          frame="data:image/jpeg;base64,"+jpeg, sentences=["What can you see?"])
        self.assertEqual(result, plan)
        self.connect.assert_called_with("127.0.0.1", 11434, timeout=60)
        first, second = self.connect.return_value.request.call_args_list
        self.assertEqual(first.args[1], "/api/show")
        self.assertEqual(json.loads(first.args[2]), {"model": "local-vision:3b"})
        self.assertEqual(second.args[1], "/api/chat")
        body = json.loads(second.args[2])
        self.assertNotIn(self.clip["path"], str(body))
        user = body["messages"][-1]
        self.assertEqual(user["images"], [jpeg])
        payload = json.loads(user["content"])
        self.assertEqual(payload["history"], ["What can you see?"])
        self.assertEqual(payload["context"]["scope"], dict(start=1, end=3))

    def test_reject_entire_invalid_model_response(self):
        self.prepare(dict(message="Try deleting.", actions=[dict(op="delete")]))
        self.assertEqual(self.ask("Suggest a different cut")["actions"], [])
        for action in (dict(op="delete"), dict(op="save"), dict(op="mute", target="other"),
                       dict(op="set", field="path", value="/tmp/file"),
                       dict(op="set", field="opacity", value=True),
                       dict(op="set", field="scale", value=float("nan")),
                       dict(op="set", field="effect", value="unknown"),
                       dict(op="marker", text="x"*101)):
            self.prepare(dict(message="Change it", actions=[dict(op="title", text="Hi"), action]))
            self.assertEqual(self.ask("Improve the mood")["actions"], [])

    def test_cloud_alias_and_bad_frame_stop_before_prompt(self):
        os.environ["REEL_CHAT_MODEL"] = "some:cloud"
        self.assertFalse(self.ask("Describe this")["actions"])
        self.connect.assert_not_called()
        os.environ["REEL_CHAT_MODEL"] = "alias"
        response = self.connect.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"remote_host":"remote"}'
        self.assertFalse(self.ask("Describe this")["actions"])
        self.assertEqual(self.connect.call_count, 1)
        response.read.return_value = b'{"capabilities":["vision"]}'
        self.assertFalse(self.ask("Describe this", frame="https://invalid")["actions"])
        self.assertEqual(self.connect.call_count, 2)


if __name__ == "__main__":
    unittest.main()
