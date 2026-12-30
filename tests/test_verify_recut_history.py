"""Track measured and human confirmations across local review_loop revisions."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import review_loop


PLANS = [f"{n:020x}" for n in range(10, 16)]


class RecutHistory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.form = review_loop.template()
        self.form["checks"] = dict.fromkeys(self.form["checks"], "pass")

    def record(self, name, previous=None, *, title=False, story=False, **options):
        problems = [dict(code="title_clipped", severity="error", clipId="label", start=1,
                         end=2, message="Title outside the frame")] if title else []
        report = dict(quality=dict(duration=3, samples=90, issues=problems, width=320, height=480, fps=30,
                                   summary=dict(errors=len(problems), truncated=False)),
                      director=dict(duration=3, audio=True, recommendations=[]))
        form = copy.deepcopy(self.form)
        if story:
            form["checks"]["story"] = "fail"
        dest = self.root / name
        dest.mkdir()
        before = copy.deepcopy(previous)
        verdict = review_loop.record(report, dest, previous=previous, manual=form, **options)
        self.assertEqual(previous, before)
        self.assertEqual(verdict, json.loads((dest / "verdict.json").read_text(encoding="utf-8")))
        return verdict

    def test_confirmations_are_separate_and_reopened_findings_leave_closed(self):
        initial = self.record("initial", cut="demo", title=True, story=True)
        ids = {row["source"]: row["id"] for row in initial["fixes"]}
        title, story = ids["quality"], ids["manual"]
        passed = self.record("checked", initial, verified=[title], resolved=[story],
                             verification_history=PLANS[:1])
        self.assertEqual(passed["cut"], "demo")
        self.assertEqual(passed["verdict"], "ready")
        self.assertEqual(passed["changes"]["resolved"], [story])
        self.assertEqual(passed["changes"]["verified"], [title])
        closed = sorted([title, story])
        self.assertEqual(passed["changes"]["closed"], closed)

        later = self.record("later", self.root / "checked")
        self.assertEqual(later["verificationHistory"], PLANS[:1])
        self.assertEqual(later["changes"]["closed"], closed)
        for state in ("resolved", "verified", "unconfirmed"):
            self.assertEqual(later["changes"][state], [])
        returns = self.record("returns", later, title=True, verification_history=PLANS[:2])
        self.assertEqual(returns["verificationHistory"], PLANS[:2])
        self.assertEqual(returns["verdict"], "recut")
        self.assertEqual(returns["changes"]["closed"], [story])
        self.assertEqual(returns["changes"]["reopened"], [title])
        self.assertEqual(returns["changes"]["new"], [])
        self.assertEqual(returns["changes"]["open"], [])
        again = self.record("again", returns, title=True)
        self.assertEqual(again["changes"]["open"], [title])
        self.assertEqual(again["changes"]["reopened"], [])
        missing = self.record("missing", again)
        self.assertEqual(missing["changes"]["unconfirmed"], [title])
        self.assertEqual(missing["verdict"], "incomplete")

    def test_legacy_resolved_history_survives_an_intermediate_clean_revision(self):
        legacy = self.record("legacy", cut="demo")
        self.assertNotIn("verificationHistory", legacy)
        issue = self.record("reference", story=True)["priority"]["id"]
        legacy["changes"] = dict(new=[], open=[], unconfirmed=[], resolved=[issue])
        migrated = self.record("migrated", legacy)
        self.assertEqual(migrated["changes"]["closed"], [issue])
        returned = self.record("returned", self.root / "migrated", story=True)
        self.assertEqual(returned["changes"]["reopened"], [issue])
        self.assertEqual(returned["changes"]["closed"], [])

    def test_only_prior_absent_findings_can_be_verified_once(self):
        old = self.record("initial", cut="demo", title=True)
        key = old["priority"]["id"]
        cases = [dict(verified=[key], resolved=[key]), dict(verified=[key], title=True),
                 dict(verified=["unseen"]), dict(verified=[key, key]), dict(verified=[key], cut="other")]
        for i, options in enumerate(cases):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.record(str(i), old, verification_history=PLANS[:1], **options)
            self.assertFalse(any((self.root / str(i)).iterdir()))
        closed = self.record("closed", old, verified=[key], verification_history=PLANS[:1])
        with self.assertRaises(ValueError):
            self.record("double", closed, resolved=[key])

    def test_prior_ids_must_be_well_formed_and_unique(self):
        old = self.record("initial")
        for i, invalid in enumerate((["../unsafe"], ["title", "title"], [False], "title")):
            malformed = copy.deepcopy(old)
            malformed["changes"]["closed"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.record(str(i), malformed)

    def test_measured_confirmation_requires_a_current_technical_baseline(self):
        prior = self.record("initial", title=True, story=True)
        ids = {row["source"]: row["id"] for row in prior["fixes"]}
        with self.assertRaises(ValueError):
            self.record("manual", prior, verified=[ids["manual"]], verification_history=PLANS[:1])
        pending = self.record("absent", prior)
        self.assertIn(ids["quality"], pending["changes"]["unconfirmed"])
        with self.assertRaises(ValueError):
            self.record("pending", pending, verified=[ids["quality"]], verification_history=PLANS[:1])

    def test_prior_states_cannot_contradict_an_active_finding(self):
        old = self.record("initial", title=True)
        key = old["priority"]["id"]
        self.assertEqual(old["changes"]["new"], [key])
        for state in ("open", "reopened", "unconfirmed", "closed"):
            malformed = copy.deepcopy(old)
            malformed["changes"][state] = [key]
            with self.subTest(state=state), self.assertRaises(ValueError):
                self.record(state, malformed)

    def test_plan_history_is_ordered_bounded_and_append_only(self):
        prior = self.record("initial", verification_history=PLANS[:2])
        bad = [[], PLANS[:1], PLANS[1:3], PLANS[:2][::-1], PLANS[:2] + PLANS[:1],
               PLANS, PLANS[:2] + ["A"*20], PLANS[:2] + ["x"*20], PLANS[:2] + ["1"*19]]
        for i, history in enumerate(bad):
            with self.subTest(history=history), self.assertRaises(ValueError):
                self.record(str(i), prior, verification_history=history)
        final = self.record("final", prior, verification_history=PLANS[:5])
        self.assertEqual(final["verificationHistory"], PLANS[:5])

    def test_invalid_prior_plan_history_cannot_be_inherited(self):
        old = self.record("initial")
        old["verificationHistory"] = PLANS[:1] * 2
        with self.assertRaises(ValueError):
            self.record("next", old)


if __name__ == "__main__":
    unittest.main()
