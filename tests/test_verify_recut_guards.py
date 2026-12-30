"""An unapproved, stale or invalid recut must never reach the renderer."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import recut_plan
import review_loop
import timeline
import verify_recut


class VerifyRecutGuards(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project.json"
        self.verdict = self.root / "verdict.json"
        self.edits = self.root / "edits.json"
        self.out = self.root / "verified"
        self.data = dict(version=2, width=320, height=480, fps=30, clips=[
            dict(id="label", kind="text", track=1, text="Demo", at=0, duration=2, y=.01)])
        self.project.write_text(json.dumps(self.data))
        issue = dict(code="title_clipped", severity="error", clipId="label", start=0,
                     end=2, message="Title outside frame")
        report = dict(quality=dict(duration=2, samples=60, issues=[issue], width=320, height=480,
                                   fps=30, summary=dict(errors=1, truncated=False)),
                      director=dict(duration=2, audio=False, recommendations=[]))
        self.review = review_loop.record(report, self.root, cut="demo")
        self.edits.write_text(json.dumps([dict(fix=self.review["priority"]["id"],
                                               clip="label", op="y", value=.5)]))

    def preview(self, name="proposal"):
        result = recut_plan.cli(["preview", str(self.project), str(self.verdict), str(self.edits),
                                 "--clip", "label", "--out", str(self.root / name)])
        return Path(result["preview"]), result["plan"]

    def refuse(self, plan, token):
        args = [str(self.project), str(self.verdict), str(plan), "--out", str(self.out)]
        if token is not None:
            args.extend(["--approved-plan", token])
        originals = {p: p.read_bytes() for p in (self.project, self.verdict, plan)}
        with patch.object(timeline, "render", side_effect=AssertionError("unexpected render")) as render:
            if token is None:
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                    verify_recut.cli(args)
                self.assertEqual(error.exception.code, 2)
            else:
                with self.assertRaises(ValueError):
                    verify_recut.cli(args)
            render.assert_not_called()
        self.assertFalse(self.out.exists())
        for path, raw in originals.items():
            self.assertEqual(path.read_bytes(), raw)

    def test_explicit_approval_and_unchanged_inputs_required(self):
        plan, token = self.preview()
        self.refuse(plan, None)
        self.refuse(plan, "0" * 20)
        self.project.write_text(json.dumps(dict(self.data, background="#123456")))
        self.refuse(plan, token)
        self.project.write_text(json.dumps(self.data))
        self.verdict.write_text(json.dumps(dict(self.review, cut="another")))
        self.refuse(plan, token)

    def test_locks_and_duplicate_operations_are_rechecked_with_matching_token(self):
        plan, _ = self.preview()
        original = json.loads(plan.read_bytes())
        for fields in (dict(lockedTracks=[1]), dict(lockedTracks=[True]), dict(clips=None),
                       dict(edits=original["edits"] * 2)):
            with self.subTest(fields=fields):
                changed = dict(original, **fields)
                plan.write_text(json.dumps(changed))
                self.refuse(plan, recut_plan._digest(changed)[:20])

    def test_locks_in_source_are_enforced_before_rendering(self):
        plan, _ = self.preview()
        original = json.loads(plan.read_bytes())
        for fields in (dict(lockedTracks=[1]), dict(trackSettings={"1": {"locked": True}}),
                       dict(clips=[dict(self.data["clips"][0], locked=True)])):
            with self.subTest(fields=fields):
                source = dict(self.data, **fields)
                self.project.write_text(json.dumps(source))
                changed = dict(original, project=recut_plan._digest([str(self.project), source]))
                plan.write_text(json.dumps(changed))
                self.refuse(plan, recut_plan._digest(changed)[:20])

    def test_duplicate_invalid_or_exhausted_verification_history(self):
        ids = [f"{i:020x}" for i in range(5)]
        for index, history in enumerate(([ids[0]] * 2, ids, ["bad"], [True], ids[0])):
            with self.subTest(history=history):
                self.verdict.write_text(json.dumps(dict(self.review, verificationHistory=history)))
                self.refuse(*self.preview(f"proposal-{index}"))

    def test_contradictory_previous_verdict(self):
        for index, verdict in enumerate(("ready", "incomplete", "invented", None)):
            self.verdict.write_text(json.dumps(dict(self.review, verdict=verdict)))
            self.refuse(*self.preview(f"inconsistent-{index}"))

    def test_current_plan_already_in_history(self):
        plan, token = self.preview()
        self.verdict.write_text(json.dumps(dict(self.review, verificationHistory=[token])))
        # The altered verdict would also fail the later digest comparison.
        # Ensure a repeated approval is refused before any application attempt.
        with patch.object(recut_plan, "apply_plan", side_effect=AssertionError("replayed plan")):
            self.refuse(plan, token)


if __name__ == "__main__":
    unittest.main()
