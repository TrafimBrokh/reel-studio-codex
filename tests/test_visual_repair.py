"""Synthetic fixtures, real rendered frames and mocked local face detections."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import timeline
import visual_qa
import visual_repair


def title(id="card", **kwargs):
    return dict(dict(id=id, kind="text", at=0, duration=.4, track=2, fontSize=16, text="HELLO"), **kwargs)


class Repairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="reel repair ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.video = cls.root/"movie with spaces.mp4"
        cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=240x240:r=25:d=1",
               "-c:v", "libx264", "-threads", "1", str(cls.video)]
        subprocess.run(cmd, check=True)
        cls.audible = cls.root/"voice.mp4"
        subprocess.run(cmd[:7]+["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "1",
                                "-c:a", "aac"]+cmd[7:-1]+[str(cls.audible)], check=True)

    def setUp(self):
        self.base = dict(id="first", at=0, duration=1, track=0, kind="video", path=self.video.name)
        self.data = dict(version=2, fps=25, width=240, height=240, clips=[self.base])
        self.path = self.root/"project.json"
        self.dest = self.root/self._testMethodName

    def apply(self, issues, locked=()):
        checked = timeline.validate(self.data, self.root)
        return visual_repair._apply(self.data, checked, issues, locked)

    def gap(self, n=2):
        self.base["duration"] = .4
        self.data["clips"].append(dict(self.base, id="second", at=(10+n)/25, duration=(15-n)/25))
        return dict(code="visual_gap", start=.4, end=(10+n)/25)

    def test_move_and_shrink_keeps_the_words(self):
        card = title(x=-.5, y=.98, text="W"*16, fontSize=17, caption=True)
        self.data["clips"].append(card)
        changes, skipped = self.apply([dict(code="title_clipped", clipId="card")])
        self.assertEqual(len(changes), 1)
        self.assertEqual(skipped, [])
        self.assertGreater(card["x"], 0)
        self.assertLess(card["scale"], 1)
        self.assertTrue(visual_repair._inside(visual_qa.title_bounds(card, 240, 240), visual_qa.SAFE))
        self.assertTrue(card["caption"])
        self.assertEqual(card["text"], "W"*16)

    def test_never_move_locked_animated_or_hidden_text(self):
        for state, fields, locks in [({}, {}, [2]), ({"locked": True}, {}, ()),
                                      ({}, {"keyframes": [dict(t=.4, y=.5)]}, ()),
                                      ({"hidden": True}, {}, ())]:
            self.data["trackSettings"] = {"2": state}
            self.data["clips"] = [self.base, title(y=.97, **fields)]
            before = copy.deepcopy(self.data)
            self.assertFalse(self.apply([dict(code="title_clipped", clipId="card")], locks)[0])
            self.assertEqual(before, self.data)

    def test_skip_deliberate_ambiguous_or_unavailable_gap(self):
        for fields, n in [({}, 5), ({"fadeOut": .12}, 1), ({"mask": "circle"}, 2),
                          ({"path": self.audible.name}, 2), ({"offset": .6}, 1)]:
            self.data["clips"] = [self.base]
            gap = self.gap(n)
            self.base.update(fields)
            before = copy.deepcopy(self.data)
            changes, skipped = self.apply([gap])
            self.assertEqual(len(skipped), 1)
            self.assertFalse(changes)
            self.assertEqual(before, self.data)
            for key in fields:
                self.base.pop(key)
            self.base["path"] = self.video.name

    def test_same_track_handles_or_locked_and_false_gap(self):
        gap = self.gap()
        self.assertFalse(self.apply([gap], locked=[0])[0])
        self.assertFalse(self.apply([dict(gap, start=.2)])[0])
        self.base["offset"] = .6
        right = self.data["clips"][1]
        right.update(offset=.4)
        self.assertEqual(self.apply([gap])[0][0]["clipId"], "second")
        self.assertAlmostEqual(right["offset"], .32)
        self.assertAlmostEqual(right["at"], .4)
        self.assertAlmostEqual(right["duration"], .6)

    def test_gap_cannot_replay_following_frames(self):
        gap = self.gap()
        self.data["clips"][1]["offset"] = .4
        self.assertFalse(self.apply([gap])[0])

    def test_no_faces_without_safe_proposal(self):
        self.data["clips"].append(title())
        for y in [None, .5, float("nan"), -.5, .99]:
            e = dict(suggestedY=y, faceBoxes=[[.25, .25, .75, .75]])
            self.assertFalse(self.apply([dict(code="face_title", clipId="card", evidence=e)])[0])

    def test_cannot_move_a_title_onto_a_second_face(self):
        self.data["clips"].append(title())
        evidence = dict(suggestedY=.74, faceBoxes=[[.4,.4,.6,.6], [.3,.7,.5,.75]])
        self.assertFalse(self.apply([dict(code="face_title", clipId="card", evidence=evidence)])[0])

    def test_mismatch_and_failed_export_leave_no_copy(self):
        self.data["clips"].append(title(y=.97))
        self.path.write_text(json.dumps(dict(self.data, width=120)))
        with self.assertRaisesRegex(ValueError, "full export"):
            visual_repair.repair(self.video, self.path, self.dest)
        self.assertFalse(self.dest.exists())
        self.path.write_text(json.dumps(self.data))
        with patch.object(timeline, "render", side_effect=ValueError("injected")):
            with self.assertRaisesRegex(ValueError, "injected"):
                visual_repair.repair(self.video, self.path, self.dest,
                                     report={"issues": [{"code": "title_unsafe", "clipId": "card"}]})
        self.assertFalse(self.dest.exists())

    def test_unknown_issue_does_not_authorize_an_edit(self):
        self.path.write_text(json.dumps(self.data))
        original = self.path.read_bytes()
        report = {"issues": [{"code": "freeze", "message": "remove all", "clipId": self.base["id"]}]}
        result = visual_repair.repair(self.video, self.path, self.dest, report=report)
        self.assertFalse(result["changes"])
        self.assertIsNone(result["video"])
        self.assertIsNone(result["after"])
        self.assertEqual(original, self.path.read_bytes())
        with self.assertRaises(FileExistsError):
            visual_repair.repair(self.video, self.path, self.dest, report=report)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_real_render_and_review_on_preserved_project(self):
        self.gap()
        self.data["clips"].extend([title(y=.98), title("bottom", track=1, y=.38),
                                   title("top", track=3, y=.38)])
        self.data.update(custom="keep", referenceLinks=[dict(path=self.video.name)])
        self.data["clips"][1].update(extra="retain")
        self.path.write_text(json.dumps(self.data))
        source = timeline.render(self.data, self.root, self.root/"initial")
        untouched = [p.read_bytes() for p in (source, self.path, self.video)]
        result = visual_repair.repair(source, self.path, self.dest)
        self.assertEqual([p.read_bytes() for p in (source, self.path, self.video)], untouched)
        self.assertEqual({i["code"] for i in result["changes"]},
                         {"title_clipped", "title_collision", "visual_gap"})
        self.assertTrue((self.dest/result["video"]).is_file())
        self.assertTrue((self.dest/"after"/"report.json").is_file())
        self.assertTrue((self.dest/"before"/"report.json").is_file())
        self.assertFalse([i for i in result["after"]["issues"]
                          if i["code"] in visual_repair.TITLES | {"visual_gap"}])
        fixed = json.loads((self.dest/result["project"]).read_text())
        self.assertEqual(fixed["custom"], "keep")
        self.assertEqual(fixed["clips"][1]["extra"], "retain")
        self.assertEqual((self.dest/fixed["referenceLinks"][0]["path"]).resolve(), self.video)
        self.assertEqual(timeline.validate(fixed, self.dest)["clips"][0]["duration"], .48)
        self.assertAlmostEqual(result["after"]["duration"], 1, places=2)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_local_face_suggestion_is_verified(self):
        self.data["clips"].append(title())
        self.path.write_text(json.dumps(self.data))
        report = dict(issues=[dict(code="face_title", clipId="card",
                                   evidence=dict(suggestedY=.74, faceBoxes=[[.4,.4,.6,.6]]))])
        face = types.ModuleType("face_review")
        face.analyze = unittest.mock.Mock(return_value={"issues": []})
        with patch.dict(sys.modules, {"face_review": face}):
            result = visual_repair.repair(self.video, self.path, self.dest, report=report)
        face.analyze.assert_called_once()
        self.assertEqual(result["changes"][0]["updated"], {"y": .74})
        self.assertEqual(result["afterFaces"], {"issues": []})


if __name__ == "__main__":
    unittest.main()
