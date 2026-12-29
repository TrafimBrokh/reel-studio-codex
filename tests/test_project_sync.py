"""Exercise two local machines and a delayed file provider, without a network or account."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import project_sync as sync
import studio
import tool_sync
import versions


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class ProjectSync(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cloud = self.root/"Shared folder"
        self.cloud.mkdir()
        env = patch.dict(os.environ, {sync.ENV:str(self.cloud), sync.EXTRA:""})
        env.start()
        self.addCleanup(env.stop)
        self.a = self.root/"Mac A"/"Cut one.json"
        self.b = self.root/"Mac B"/"Other.json"
        self.a.parent.mkdir()
        self.b.parent.mkdir()
        self.one = sync.Sync(self.a, "demo-1")
        self.two = sync.Sync(self.b, "demo-1")
        self.project = dict(name="Первая", version=2, fps=25, custom={"tag":"kept"},
                            clips=[dict(id="shot", kind="image", path="Shot 1.png", at=0, duration=2, track=0)])
        Image.new("RGB", (72, 72), "gold").save(self.a.parent/"Shot 1.png")
        write_json(self.a, self.project)

    def cli(self, *args):
        return json.loads(subprocess.check_output([sys.executable, "-B", str(S/"project_sync.py"), *args]))

    def test_cli_versions_imports_dedup_and_generated_media(self):
        version = versions.snapshot(self.a, "Old edit")
        store = self.one.storage
        generated = store/"plates"/"title.png"
        generated.parent.mkdir()
        Image.new("RGB", (72, 72), "cyan").save(generated)
        Image.new("RGB", (72, 72), "silver").save(store/"unused.png")
        write_json(store/"imports.json", ["unused.png"])
        clip = self.project["clips"][0]
        clip["path"] = str(generated.relative_to(self.a.parent))
        self.project["clips"].append(dict(clip, id="copy", at=2))
        write_json(self.a, self.project)
        status = self.cli("push", self.a, "demo-1")
        self.assertEqual(self.cli("list"), ["demo-1"])
        self.assertEqual(status, self.cli("push", self.a, "demo-1"))
        self.assertEqual(len(list(self.one.media.iterdir())), 3)
        self.assertFalse(any(b"Mac A" in f.read_bytes() for f in self.cloud.rglob("*.json")))
        self.cli("pull", self.b, "demo-1")
        self.assertEqual(versions.list_versions(self.b), [version])
        previous = versions.load_version(self.b, version["id"])
        self.assertEqual((self.b.parent/previous["clips"][0]["path"]).read_bytes(),
                         (self.a.parent/"Shot 1.png").read_bytes())
        self.assertEqual(len(sync.imports(self.two.storage)), 1)
        result = json.loads(self.b.read_bytes())
        self.assertEqual(result["fps"], 25)
        self.assertEqual(result["custom"], {"tag":"kept"})
        for c in result["clips"]:
            self.assertEqual((self.b.parent/c["path"]).read_bytes(), generated.read_bytes())
        self.assertEqual(self.two.push(), status["heads"][0])

    def test_stale_push_and_restoring_history_without_overwrite(self):
        initial = self.one.push()
        self.two.pull()
        write_json(self.a, dict(self.project, name="Second"))
        current = self.one.push()
        self.assertTrue(self.two.status()["incoming"])
        with self.assertRaises(ValueError):
            self.two.push()
        write_json(self.b, dict(json.loads(self.b.read_bytes()), name="Local"))
        with self.assertRaises(ValueError):
            self.two.pull()
        self.two.pull(current, allow_replace=True)
        backup = versions.list_versions(self.b)[0]
        self.assertEqual(versions.load_version(self.b, backup["id"])["name"], "Local")
        self.two.pull(initial, allow_replace=True)
        rolled = self.two.push()
        self.assertNotIn(rolled, [initial, current])
        self.assertEqual(len(self.one.status()["history"]), 3)
        self.assertEqual(self.one.pull()["name"], "Первая")

    def test_offline_branches_are_both_recoverable(self):
        self.one.push()
        delayed = self.root/"Offline copy"
        shutil.copytree(self.cloud, delayed)
        write_json(self.a, dict(self.project, name="Edit A"))
        head_a = self.one.push()
        with patch.dict(os.environ, {sync.ENV:str(delayed)}):
            offline = sync.Sync(self.b, "demo-1")
            data = offline.pull()
            write_json(self.b, dict(data, name="Edit B"))
            head_b = offline.push()
        shutil.copytree(delayed, self.cloud, dirs_exist_ok=True)
        status = self.one.status()
        self.assertTrue(status["conflict"])
        self.assertEqual(set(status["heads"]), {head_a, head_b})
        with self.assertRaises(ValueError):
            self.one.pull()
        with self.assertRaises(ValueError):
            self.one.pull(head_b, expected=[head_b], allow_replace=True)
        self.one.pull(head_b, expected=status["heads"], allow_replace=True)
        merged = self.one.push()
        self.assertEqual(self.one.status()["heads"], [merged])
        self.assertEqual(self.two.pull()["name"], "Edit B")
        self.assertEqual(self.one.pull(head_a, allow_replace=True)["name"], "Edit A")

    def test_partial_provider_and_tampering_leave_local_edit(self):
        self.one.push()
        self.two.pull()
        before = self.b.read_bytes()
        Image.new("RGB", (72, 72), "orange").save(self.a.parent/"new.png")
        self.project["clips"][0]["path"] = "new.png"
        write_json(self.a, self.project)
        head = self.one.push()
        image = self.a.parent/"new.png"
        obj = self.one.media/(sync.checksum(image) + ".png")
        obj.write_bytes(b"partial")
        with self.assertRaises(ValueError):
            self.two.pull()
        self.assertEqual(self.b.read_bytes(), before)
        obj.unlink()
        obj.symlink_to(image)
        with self.assertRaises(ValueError):
            self.two.pull()
        row = sync.get(self.one.records, head)
        fake = dict(self.project, clips=[dict(self.project["clips"][0], path="../../secret.png")])
        tid = sync.put(self.one.timelines, fake)
        bad = sync.put(self.one.records, dict(row, parents=[head], timeline=tid))
        with self.assertRaises(ValueError):
            self.two.pull()
        self.assertEqual(self.b.read_bytes(), before)
        (self.one.records/(bad+".json")).write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.two.status()

    def test_local_permissions_and_path_guards(self):
        with patch.dict(os.environ, {sync.ENV:""}):
            with self.assertRaises(ValueError):
                sync.Sync(self.a, "demo")
        for key in ["../bad", "/tmp", "a/b", ".", "", "x"*49]:
            with self.assertRaises(ValueError):
                sync.Sync(self.a, key)
        external = self.root/"private.png"
        external.write_bytes((self.a.parent/"Shot 1.png").read_bytes())
        (self.a.parent/"link.png").symlink_to(external)
        for name in ["../private.png", str(external), "link.png"]:
            self.project["clips"][0]["path"] = name
            write_json(self.a, self.project)
            with self.assertRaises(ValueError):
                self.one.push()
        self.assertFalse(self.one.cloud.exists())
        self.one.cloud.symlink_to(self.a.parent)
        with self.assertRaises(ValueError):
            sync.Sync(self.a, "demo-1")

    def test_explicit_extra_media_tree_and_frozen_versions(self):
        media = self.root/"Approved footage"
        media.mkdir()
        original = media/"frame.png"
        (self.a.parent/"Shot 1.png").rename(original)
        self.project["clips"][0]["path"] = "../Approved footage/frame.png"
        write_json(self.a, self.project)
        version = versions.snapshot(self.a, "Original")
        with self.assertRaises(ValueError):
            self.one.push()
        with patch.dict(os.environ, {sync.EXTRA:str(media)}):
            self.one.push()
        original.unlink()
        write_json(self.a, dict(self.project, clips=[]))
        self.one.push()
        self.two.pull()
        snapshot = versions.load_version(self.b, version["id"])
        self.assertTrue((self.b.parent/snapshot["clips"][0]["path"]).is_file())

    def test_effect_sources_and_unknown_metadata(self):
        store = self.one.storage
        for n in (1, 2):
            with wave.open(str(store/f"audio-{n}.wav"), "wb") as file:
                file.setparams((1, 2, 8000, 0, "NONE", ""))
                file.writeframes(bytes([n, 0])*8000)
        dry, wet = [str((store/f"audio-{n}.wav").relative_to(self.a.parent)) for n in (1, 2)]
        write_json(store/"imports.json", ["audio-1.wav", "audio-2.wav"])
        clip = dict(id="sound", kind="audio", track=1, at=0, duration=1, path=wet,
                    audioFx=dict(source=dry, rendered=wet, original="../../outside.wav"))
        self.project["clips"].append(clip)
        write_json(self.a, self.project)
        self.one.push()
        data = self.two.pull()
        sound = data["clips"][1]
        self.assertEqual(sound["audioFx"]["rendered"], sound["path"])
        self.assertEqual(sound["audioFx"]["original"], sound["audioFx"]["source"])
        self.assertIn(sound["audioFx"]["source"], studio.Project(self.b, self.root).assets)
        clip["audioFx"]["source"] = "../../private.wav"
        write_json(self.a, self.project)
        with self.assertRaises(ValueError):
            self.one.push()

    def test_studio_resume_and_save_again(self):
        write_json(self.b, dict(version=2, clips=[]))
        editor = studio.Project(self.b, self.root)
        def run(action, **options):
            return tool_sync.handle(editor, dict(project=editor.project, action=action, key="demo-1", **options))
        first = self.one.push()
        self.assertIn("demo-1", run("config")["keys"])
        result = run("pull", heads=[first], revision=first)
        self.assertEqual(result["project"], editor.project)
        self.assertIn(editor.project["clips"][0]["path"], editor.assets)
        self.assertEqual(run("config")["linked"], "demo-1")
        with self.assertRaises(ValueError):
            run("push", path="other")
        with self.assertRaises(ValueError):
            tool_sync.handle(editor, dict(project=dict(editor.project, name="unsaved"), action="push", key="demo-1"))
        editor.save(dict(editor.project, name="Edited"))
        run("push")
        self.assertEqual(self.one.pull()["name"], "Edited")

    @unittest.skipUnless(shutil.which("node"), "Needs Node")
    def test_editor_opt_in_save_event(self):
        script = """
          const fs = require('node:fs'), assert = require('node:assert/strict');
          let tool, callback, requests = [], saved = '{}', project = {}, saving = false;
          const window = {addEventListener(type, cb){assert.equal(type, 'reel:saved');callback=cb;}};
          const registerTool = item => tool = item;
          const setInterval = () => {}, toast = () => {};
          const request = async (path, body) => {
            requests.push(body);
            return {enabled:true, keys:['demo-1'], linked:'demo-1', history:[], key:'demo-1'};
          };
          const Option = function(){};
          const auto = {}, fake = {replaceChildren(){}, querySelector(){return {};},
            querySelectorAll(s){return s==='input' ? [{}, auto] : [this, this, this];}};
          const toolDialog = () => fake;
          eval(fs.readFileSync(process.argv[1], 'utf8'));
          (async () => {
            callback({detail:saved});
            assert.equal(requests.length, 0);
            await tool.run();
            auto.checked = true; auto.onchange();
            saved = '{"name":"saved snapshot"}';
            callback({detail:saved});
            await Promise.resolve();
            assert.equal(requests.at(-1).action, 'push');
            assert.equal(requests.at(-1).project.name, 'saved snapshot');
            auto.checked = false; auto.onchange();
            const count = requests.length;
            callback({detail:saved});
            await Promise.resolve();
            assert.equal(requests.length, count);
          })().catch(e=>{console.error(e);process.exitCode=1;});
        """
        subprocess.run(["node", "-e", script, str(S.parent/"assets/editor/tools/sync.js")], check=True)
