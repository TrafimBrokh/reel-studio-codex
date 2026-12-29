"""Offline editor profiles, opt-in persistence, watchlist and insertion events."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import style_memory as styles
import tool_profiles
import trends
from project import validate


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "private project.json"
        self.library = self.root / "style data"
        mock = patch.object(styles, "LIBRARY", self.library)
        mock.start()
        self.addCleanup(mock.stop)
        self.project = dict(version=2, fps=25, width=1000, height=1500, clips=[
            dict(id="x", kind="text", track=1, text="private words", at=0, duration=2,
                 fontSize=80, color="#EBCC00")])

    def check(self, project, allow_empty):
        return validate(project, self.root, allow_empty=allow_empty)

    def call(self, action, channel="A / Б", **opts):
        return tool_profiles.handle(self, dict(dict(project=self.project, action=action,
                                                   channel=channel), **opts))

    def configure(self, channel="A / Б", learn=True, insert=False):
        return self.call("configure", channel, autoLearn=learn, autoStyle=insert,
                         creators=["@Test", "test", "again"])

    def test_only_confirmed_saves_of_one_project(self):
        self.assertIsNone(self.call("current")["active"])
        self.assertEqual(self.call("saved")["samples"], 0)
        self.configure(insert=True)
        other = deepcopy(self.project)
        other["clips"][0].update(fontSize=40)
        self.assertEqual(self.call("saved", project=other)["samples"], 0)
        self.call("saved")
        self.assertEqual(self.call("saved")["samples"], 1)
        self.project = other
        row = self.call("saved")
        self.assertEqual(row["style"]["titleSize"], .06)
        self.assertEqual(row["recent"][0]["changes"]["titleSize"], [.08, .04])
        self.assertEqual(row["creators"], ["@test", "@again"])
        self.assertEqual(self.call("current")["active"], row)
        self.assertNotIn("private", next(self.library.glob("*.json")).read_text())
        self.path = self.root / "other.json"
        self.assertIsNone(self.call("current")["active"])
        self.project["clips"][0]["fontSize"] = 20
        self.assertEqual(self.call("saved")["samples"], 2)
        self.assertEqual(self.call("accept")["samples"], 3)
        self.path = self.root / "private project.json"
        self.configure(channel="B")
        self.assertFalse(self.call("inspect")["autoLearn"])
        self.assertEqual(self.call("current")["active"]["channel"], "B")
        self.configure(channel="B", learn=False)
        self.assertIsNone(self.call("current")["active"])

    def test_legacy_profile_survives_cli_updates_and_reset(self):
        self.library.mkdir()
        target = styles.profile_path(self.library, "A / Б")
        original = styles.sample_project(self.project, self.check(self.project, False))
        target.write_text(json.dumps(dict(version=1, history=[original])))
        self.assertEqual(self.call("inspect")["samples"], 1)
        self.configure()
        self.project["clips"][0]["color"] = "#000000"
        added = styles.sample_project(self.project, self.check(self.project, False))
        self.assertEqual(len(styles.memory(self.library, "A / Б", [added])), 2)
        self.assertTrue(self.call("current")["active"]["autoLearn"])
        with self.assertRaises(ValueError):
            self.call("configure", autoLearn=True, autoStyle=False, creators=["../file"])
        self.assertEqual(self.call("inspect")["creators"], ["@test", "@again"])
        with self.assertRaises(ValueError):
            self.call("reset", confirm="true")
        self.assertTrue(target.exists())
        self.call("reset", confirm=True)
        self.assertFalse(target.exists())
        self.assertIsNone(self.call("current")["active"])

    def test_apply_protects_locks_and_paths(self):
        self.project["clips"][0]["titleStyle"] = dict(family="Georgia", bold=False)
        Image.new("RGB", (20, 20)).save(self.root / "test scene.png")
        self.project["clips"].append(dict(id="y", kind="image", path="test scene.png",
                                          track=0, duration=1, at=0, effect="warm"))
        self.call("accept")
        draft = deepcopy(self.project)
        draft.update(custom=True, width=500)
        draft["clips"][0].update(fontSize=9, titleStyle=dict(family="Arial"))
        draft["clips"][1].update(effect="cool", duration=4)
        result = self.call("apply", project=draft, locked=[1])["project"]
        self.assertTrue(result["custom"])
        self.assertEqual(result["clips"][0], draft["clips"][0])
        self.assertEqual(result["clips"][1], dict(draft["clips"][1], effect="warm", fit="cover"))
        title = self.call("apply", project=draft)["project"]["clips"][0]
        self.assertEqual(title["fontSize"], 40)
        self.assertEqual(title["titleStyle"]["family"], "Georgia")
        draft["clips"].pop(0)
        with self.assertRaises(ValueError):
            self.call("apply", project=draft, locked=[0], pace=True)
        self.assertEqual(self.call("apply", project=draft, pace=True)["project"]["clips"][0]["duration"], 1)
        self.assertEqual(draft["clips"][0]["duration"], 4)

    def test_creators_rank_local_watchlist_without_writing(self):
        path = self.root / "watch list.db"
        db = trends.database(path)
        self.addCleanup(db.close)
        trends.profile(db, ["travel"])
        stamp = time.time() - 10
        for handle in ("other", "test"):
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?)",
                       (handle, stamp, handle, stamp, "", 1000, 0, 0))
        db.commit()
        self.configure()
        proc = subprocess.run([sys.executable, "-B", str(S/"style_memory.py"), "--library",
                               str(self.library), "recommend", "--channel", "A / Б", "--db", str(path)],
                              text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)["watchlist"]
        self.assertEqual(report["recommendations"][0]["handle"], "test")
        self.assertEqual(report["interests"], ["@again", "@test", "travel"])
        self.assertEqual([r[0] for r in db.execute("SELECT term FROM interests")], ["travel"])

    @unittest.skipUnless(shutil.which("node"), "requires Node for editor events")
    def test_editor_events(self):
        script = (S.parent / "assets/editor/tools/profiles.js").read_text()
        harness = """
const assert = require("node:assert/strict");
const registerTool = item => assert.equal(item.id,"profiles");
const events = {}, window = {addEventListener:(event,fn)=>events[event]=fn};
const project = {width:500,height:900,clips:[]}, calls = [];
const toast = msg => {throw Error(msg);};
const request = async (path, data) => {
  calls.push(data);
  assert.equal(path,"tool/profiles");
  return {active:{channel:"A",autoLearn:true,autoStyle:true,
    style:{titleColor:"#CCAA00",titleSize:0.1,effect:"warm",fit:"contain"}}};
};
"""
        checks = """
setImmediate(async () => {
  const title = {kind:"text"};
  events["reel:new-clip"]({detail:title});
  assert.equal(title.fontSize,50);
  assert.equal(title.color,"#CCAA00");
  const clip = {kind:"video",duration:4};
  events["reel:new-clip"]({detail:clip});
  assert.deepEqual(clip,{kind:"video",duration:4,effect:"warm",fit:"contain"});
  await events["reel:saved"]({detail:JSON.stringify({name:"saved"})});
  assert.deepEqual(calls[1], {project:{name:"saved"},action:"saved",channel:"A"});
});
"""
        subprocess.run(["node", "-e", harness + script + checks], check=True)


if __name__ == "__main__":
    unittest.main()
