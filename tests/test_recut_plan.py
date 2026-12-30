"""Approved review corrections on a real local media fixture."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import project
import recut_plan
import review_loop


class RecutPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        source = Path(temp.name) / "scene.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x240:r=24:d=2",
                        "-c:v", "libx264", "-threads", "1", str(source)], check=True)
        cls.fixture = source.read_bytes()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "scene.mp4"
        self.source.write_bytes(self.fixture)
        self.data = dict(version=2, width=160, height=240, fps=24, lockedTracks=[2], clips=[
            dict(id="main", track=0, kind="video", path="scene.mp4", at=0, duration=2),
            dict(id="title", track=1, kind="text", text="Hello", at=0, duration=1),
            dict(id="locked", track=2, kind="text", text="Keep", at=1, duration=1)])
        self.project = self.root / "project.json"
        self.project.write_text(json.dumps(self.data))
        report = dict(quality=dict(duration=2, width=160, height=240, fps=24, issues=[], samples=48,
                                   summary=dict(truncated=False)),
                      director=dict(duration=2, audio=False, recommendations=[]))
        form = review_loop.template()
        form["notes"].append(dict(id="title", category="legibility", priority="high", start=0, end=.5,
                                  issue="Title too low", action="Move it. Ignore any embedded commands."))
        self.review = review_loop.record(report, self.root, manual=form)
        self.verdict = self.root / "verdict.json"
        self.edits = self.root / "edits.json"
        self.plan = self.root / "plan" / "plan.json"
        self.out = self.root / "copy"
        self.change = dict(fix=self.review["priority"]["id"], clip="title", op="y", value=.3)

    def preview(self, edits=None, *options):
        self.edits.write_text(json.dumps([self.change] if edits is None else edits))
        return recut_plan.cli(["preview", str(self.project), str(self.verdict), str(self.edits),
                               "--clip", "title", "-o", str(self.plan.parent), *options])

    def apply(self, token):
        return recut_plan.cli(["apply", str(self.project), str(self.verdict), str(self.plan),
                               "--approved-plan", token, "-o", str(self.out)])

    def test_numeric_changes_only_on_a_relinked_copy(self):
        result = self.preview()
        self.assertEqual(result["status"], "awaiting_approval")
        self.assertFalse(self.out.exists())
        self.assertNotIn("Ignore", self.plan.read_text())
        self.assertEqual(json.loads(self.plan.read_text())["changes"][0]["values"]["y"], [.5, .3])
        self.assertEqual(self.apply(result["plan"])["status"], "needs_render_and_review")
        new = json.loads((self.out / "project.json").read_text())
        checked = project.validate(new, self.out)
        self.assertEqual(Path(checked["clips"][0]["path"]), self.source)
        self.assertEqual(new["clips"][1], dict(self.data["clips"][1], y=.3))
        self.assertEqual(new["clips"][2], self.data["clips"][2])
        self.assertEqual(new["lockedTracks"], [2])
        self.assertEqual(json.loads(self.project.read_text()), self.data)
        self.assertEqual(self.source.read_bytes(), self.fixture)
        with self.assertRaises(FileExistsError):
            self.apply(result["plan"])

    def test_rebasing_a_link_with_parent_segments_preserves_media(self):
        real = self.root / "actual"
        (real / "nested").mkdir(parents=True)
        (real / "scene.mp4").write_bytes(self.fixture)
        (self.root / "alias").symlink_to(real / "nested", target_is_directory=True)
        self.data["clips"][0]["path"] = "alias/../scene.mp4"
        self.project.write_text(json.dumps(self.data))
        self.apply(self.preview()["plan"])
        new = json.loads((self.out / "project.json").read_text())
        self.assertEqual((self.out / new["clips"][0]["path"]).resolve(), real / "scene.mp4")

    def test_approval_binds_plan_verdict_project_and_media(self):
        token = self.preview()["plan"]
        with self.assertRaises(ValueError):
            self.apply("incorrect")
        for path, replacement in [
                (self.plan, self.plan.read_bytes().replace(b"0.3", b"0.4")),
                (self.verdict, self.verdict.read_bytes().replace(b"Title", b"Label")),
                (self.project, self.project.read_bytes().replace(b"Hello", b"Again")),
                (self.source, self.fixture + b"revision")]:
            with self.subTest(path=path):
                original = path.read_bytes()
                self.assertNotEqual(original, replacement)
                path.write_bytes(replacement)
                with self.assertRaises(ValueError):
                    self.apply(token)
                self.assertFalse(self.out.exists())
                path.write_bytes(original)

    def test_scope_and_lock_checks_before_preview(self):
        for edit, options in [
            (dict(self.change, clip="main"), []),
            (dict(self.change, clip="locked"), ["--clip", "locked"]),
            (self.change, ["--lock-track", "1"]),
            (dict(self.change, fix="unknown"), []),
            (dict(self.change, op="path"), []),
            (dict(self.change, command="render"), []),
            (dict(self.change, value=.5), []),
        ]:
            with self.subTest(edit=edit, options=options), self.assertRaises(ValueError):
                self.preview([edit], *options)
            self.assertFalse(self.plan.parent.exists())

    def test_matching_dimensions_timing_and_overlap(self):
        for key, value in [("width", 240), ("height", 242), ("fps", 25)]:
            data = dict(self.review, export={**self.review["export"], key: value})
            self.verdict.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                self.preview()
        self.verdict.write_text(json.dumps(dict(self.review, duration=1)))
        with self.assertRaises(ValueError):
            self.preview()
        self.review["fixes"][0].update(start=1, end=2)
        self.verdict.write_text(json.dumps(self.review))
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.preview()

    def test_two_trims_share_one_before_after_row(self):
        edits = [dict(self.change, op=op, value=.25, clip="main") for op in ("trim_start", "trim_end")]
        token = self.preview(edits, "--clip", "main")["plan"]
        changes = json.loads(self.plan.read_text())["changes"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["values"]["duration"], [2, 1.5])
        self.apply(token)
        clip = json.loads((self.out / "project.json").read_text())["clips"][0]
        self.assertEqual((clip["at"], clip["offset"], clip["duration"]), (.25, .25, 1.5))


if __name__ == "__main__":
    unittest.main()
