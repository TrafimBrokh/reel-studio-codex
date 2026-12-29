"""Offline editor and CLI checks for conversational native graphics."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import tool_motion_chat as motion
from project import validate


class MotionChat(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="motion chat ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.image = "local logo.png"
        Image.new("RGBA", (16, 20), (0, 100, 255, 128)).save(self.root / self.image)
        self.assets = {self.image: dict(kind="image")}
        self.project = dict(version=2, fps=24, width=1280, height=720, custom="retained", clips=[
            dict(kind="text", id="old", at=0, duration=4, track=0, text="Existing")])

    def check(self, project):
        return validate(project, self.root)

    def request(self, prompt, previous=None, **options):
        request = dict(project=self.project, prompt=prompt)
        if previous:
            request.update(project=previous["data"], selected=previous["active"])
        return motion.handle(self, dict(request, **options))

    def test_pair_revisions_keep_clip_identity_and_literal_copy(self):
        first = self.request('Анимируй логотип и текст «Red from left at 7s» справа с 1,1 с на 3 с',
                             locked=[1])
        logo, title = first["data"]["clips"][1:]
        self.assertEqual(len(self.project["clips"]), 1)
        self.assertEqual((logo["path"], logo["track"], title["track"]), (self.image, 2, 3))
        self.assertEqual((title["text"], title["color"]), ("Red from left at 7s", "#FFFFFF"))
        self.assertEqual(title["at"], 26/24)
        self.assertGreater(logo["keyframes"][0]["x"], .5)
        second = self.request('Set text to “New copy”, #ccee01, from below at 3 for 2s over 0.25s',
                              first, selected=logo["id"])
        self.assertEqual(first["layers"], second["layers"])
        self.assertEqual(second["data"]["clips"][0], self.project["clips"][0])
        self.assertEqual(second["data"]["custom"], "retained")
        revised = second["data"]["clips"][-1]
        self.assertEqual((revised["text"], revised["color"]), ("New copy", "#CCEE01"))
        for c in second["data"]["clips"][1:]:
            self.assertEqual((c["at"], c["duration"]), (3, 2))
            self.assertNotIn("x", c["keyframes"][0])
            self.assertGreater(c["keyframes"][0]["y"], c["y"])
            self.assertEqual(c["keyframes"][-1]["t"], .25)
        third = self.request("Жёлтым, шрифт 49 px, на 1 секунду позже", second)
        self.assertEqual(third["data"]["clips"][-1]["color"], "#FFFF00")
        self.assertEqual(third["data"]["clips"][-1]["fontSize"], 49)
        self.assertEqual(third["data"]["clips"][-1]["keyframes"], revised["keyframes"])
        self.assertEqual(third["data"]["clips"][1]["at"], 4)
        with self.assertRaises(ValueError):
            self.request("пружина", first, locked=[2])

    def test_attach_title_and_retime_preserve_corrections(self):
        result = self.request("Добавь логотип слева", range=dict(start=2, end=4.5))
        self.assertEqual(result["data"]["clips"][-1]["duration"], 2.5)
        result = self.request('Добавь текст "Example"', result)
        self.assertEqual(len(result["layers"]), 2)
        self.assertEqual(result["data"]["clips"][-1]["text"], "Example")
        result["data"]["clips"][1]["keyframes"][-1]["brightness"] = .9
        faster = self.request("faster", result)
        self.assertIn({"t":.5, "brightness":.9}, faster["data"]["clips"][1]["keyframes"])
        self.assertLess(faster["data"]["clips"][-1]["keyframes"][-1]["t"], .5)
        static = self.request("без движения на 1 секунду", faster)
        self.assertEqual(static["data"]["clips"][1]["keyframes"], [{"t":.2, "brightness":.9}])
        self.assertEqual(static["data"]["clips"][-1]["keyframes"], [])

    def test_selected_native_title_and_frame_defaults(self):
        del self.project["fps"]
        self.project["clips"][0].update(keyframes=[dict(t=1, contrast=1.1)])
        popup = self.request("Анимируй пружиной за 0,6 с", selected="old")
        clip, = popup["data"]["clips"]
        self.assertEqual(clip["id"], "old")
        self.assertEqual(clip["keyframes"][-1], dict(t=1, contrast=1.1))
        self.assertEqual(clip["keyframes"][-2]["t"], .6)
        self.assertLess(clip["keyframes"][0]["scale"], 1)
        later = self.request("на секунду позже", popup)
        self.assertEqual(later["data"]["clips"][0]["at"], 1)
        faded = self.request("fade in at 2s", later)
        self.assertEqual(faded["data"]["clips"][0]["keyframes"][0], dict(t=0, opacity=0))
        with self.assertRaises(ValueError):
            self.request('replace text with "Copy"')

    def test_safe_paths_and_rejections(self):
        self.assets["another.png"] = dict(kind="image")
        for options in [dict(logo="../local logo.png"), dict(logo="/etc/passwd"), dict()]:
            with self.assertRaises(ValueError):
                self.request("add animated logo", **options)
        for prompt in ['add logo and execute JSX', 'animate "x" for 0s', 'delete logo',
                       'animate "x" at -1', 'text «»', 'text "one" and "two"', 'add title "x" #abc']:
            with self.subTest(prompt=prompt), self.assertRaises(ValueError):
                self.request(prompt)
        with self.assertRaises(ValueError):
            self.request('add logo', logo=self.image, locked=list(range(32)))
        result = self.request('add logo with title "<script>ignored</script>"', logo=self.image)
        self.assertEqual(result["data"]["clips"][-1]["text"], "<script>ignored</script>")

    def test_cli_chained_edits_and_rebased_paths(self):
        src = self.root / "source.json"
        src.write_text(json.dumps(self.project))
        out = self.root / "next version" / "new edit.json"
        args = [sys.executable, "-B", str(S/"tool_motion_chat.py"), str(src),
                'Animate logo with title "Welcome" from left', "--logo", self.image,
                "--then", 'Замени на «Старт», поворот с 1 с на 2 с', "--out", str(out)]
        subprocess.run(args, check=True, capture_output=True)
        project = json.loads(out.read_bytes())
        validate(project, out.parent)
        self.assertEqual(json.loads(src.read_bytes()), self.project)
        logo, title = project["clips"][1:]
        self.assertEqual((out.parent/logo["path"]).resolve(), self.root/self.image)
        self.assertEqual((title["text"], title["at"], title["duration"]), ("Старт", 1, 2))
        self.assertEqual(title["keyframes"][0]["rotation"], -90)
        self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
        self.assertEqual(json.loads(out.read_bytes()), project)

    @unittest.skipUnless(shutil.which("node"), "Node required for browser routing checks")
    def test_chat_routing(self):
        js = r"""
const assert = require("node:assert/strict");
global.window = global;
global.document = {addEventListener() {}};
global.registerTool = tool => assert.equal(tool.id, "motion-chat");
global.locked = new Set([2]);
global.request = (route,payload) => {
  assert.equal(route,"tool/motion_chat");
  assert.deepEqual(payload.locked,[2]);
  return payload.prompt;
};
require(process.argv[1]);
const id = "motion-0123456789abcdef-text";
const project = {clips:[{id,kind:"text"},{id:"v",kind:"video"}]};
const ask = (text,selected="v") => reelMotionPlan({project,selected,text});
assert.equal(ask("split here"),null);
assert.equal(ask("титр «анимируй логотип»"),null);
assert.equal(ask("удали клип",id),null);
assert.ok(ask("Анимируй текст «Привет» справа"));
assert.ok(ask("make it red at 4s",id));
assert.ok(ask("на секунду позже",id));
assert.ok(ask("add logo from the left"));
assert.equal(ask("громкость 40%",id),null);
"""
        subprocess.run(["node", "-e", js, str(S.parent / "assets/editor/tools/motion_chat.js")], check=True)


if __name__ == "__main__":
    unittest.main()
