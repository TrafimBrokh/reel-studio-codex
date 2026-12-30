"""Exercise title verification with real glyph measurements and synthetic review data."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import project
import review_rubric
import visual_qa
from verify_recut_bounds import measure


def finding(code, clip="card"):
    return dict(code=code, clipId=clip, start=0, end=2, severity="error",
                message="Check this title.")


def example(y=1, code="title_clipped"):
    clip = dict(id="card", track=1, kind="text", text="TITLE", fontSize=32, at=0, duration=2, y=y)
    raw = dict(version=2, width=480, height=800, fps=25, clips=[clip])
    before = project.validate(raw, Path.cwd())
    after = deepcopy(before)
    after["clips"][0]["y"] = .5
    report = dict(quality=dict(project=True, width=480, height=800, fps=25, duration=2,
                               samples=50, summary=dict(truncated=False), issues=[]),
                  director=dict(projectMatchesDuration=True, duration=2, audio=False,
                                recommendations=[]))
    old_report = deepcopy(report)
    old_report["quality"]["issues"].append(finding(code))
    previous = review_rubric.synthesize(old_report)
    edit = dict(fix=previous["fixes"][0]["id"], clip="card", op="y", value=.5)
    return dict(before=before, after=after, plan=dict(edits=[edit]), report=report, previous=previous)


class VerifyRecutBounds(unittest.TestCase):
    def test_measures_clipped_and_unsafe_titles_without_mutating_inputs(self):
        for y, code in ((1, "title_clipped"), (.95, "title_unsafe")):
            with self.subTest(code=code):
                args = example(y, code)
                original = deepcopy(args)
                evidence = measure(**args)
                key = args["previous"]["fixes"][0]["id"]
                self.assertEqual(set(evidence), {key})
                self.assertEqual(evidence[key]["code"], code)
                self.assertEqual(evidence[key]["safe"], list(visual_qa.SAFE))
                for stage in ("before", "after"):
                    box = visual_qa.title_bounds(args[stage]["clips"][0], 480, 800)
                    self.assertEqual(len(evidence[key][stage]), 4)
                    for actual, expected in zip(evidence[key][stage], box):
                        self.assertAlmostEqual(actual, expected, places=5)
                self.assertEqual(args, original)

    def test_multiple_approved_fields_only_confirm_their_own_issue(self):
        args = example()
        edits = args["plan"]["edits"]
        key = edits[0]["fix"]
        args["after"]["clips"][0].update(x=.4, scale=.8)
        edits.extend([dict(edits[0], op="x", value=.4), dict(edits[0], op="scale", value=.8)])
        args["report"]["quality"]["issues"].append(finding("title_unsafe", "other"))
        self.assertEqual(set(measure(**args)), {key})
        edits.pop()
        self.assertEqual(measure(**args), {})

    def test_finding_must_match_original_bounds_and_end_inside_safe_area(self):
        for y, code in ((.5, "title_unsafe"), (1, "title_unsafe"), (.95, "title_clipped"),
                        (1, "title_collision"), (1, "face_title")):
            with self.subTest(y=y, code=code):
                self.assertEqual(measure(**example(y, code)), {})
        args = example()
        args["after"]["clips"][0]["y"] = .95
        args["plan"]["edits"][0]["value"] = .95
        self.assertEqual(measure(**args), {})

    def test_only_exact_issue_clip_and_approved_change_count(self):
        for change in (dict(fix="manual-check-legibility"), dict(clip="card-2"),
                       dict(op="x"), dict(value=.53)):
            with self.subTest(change=change):
                args = example()
                args["plan"]["edits"][0].update(change)
                self.assertEqual(measure(**args), {})
        for change in (dict(source="manual"), dict(start=.5), dict(end=1)):
            with self.subTest(change=change):
                args = example()
                args["previous"]["fixes"][0].update(change)
                self.assertEqual(measure(**args), {})
        args = example()
        for stage in ("before", "after"):
            args[stage]["clips"][0]["id"] = "other"
        args["plan"]["edits"][0]["clip"] = "other"
        self.assertEqual(measure(**args), {})

    def test_unsupported_or_obscured_titles_need_human_review(self):
        for change in (dict(mask="ellipse"), dict(effect="blur"), dict(fadeIn=.1),
                       dict(fadeOut=.1), dict(keyframes=[dict(t=1, x=.4)])):
            with self.subTest(change=change):
                args = example()
                for stage in ("before", "after"):
                    args[stage]["clips"][0].update(change)
                self.assertEqual(measure(**args), {})
        for change in (dict(text="Short"), dict(duration=1), dict(opacity=0), dict(x=.3)):
            with self.subTest(change=change):
                args = example()
                args["after"]["clips"][0].update(change)
                self.assertEqual(measure(**args), {})
        for hidden in (True, False):
            args = example()
            for stage in ("before", "after"):
                timeline = args[stage]
                if hidden:
                    timeline["trackSettings"] = {"1": {"hidden": True}}
                else:
                    timeline["clips"].append(dict(timeline["clips"][0], id="cover", track=2, y=.5))
            self.assertEqual(measure(**args), {})

    def test_incomplete_or_misaligned_evidence_cannot_confirm_a_fix(self):
        for section, changes in (
                ("quality", [dict(project=False), dict(samples=0), dict(summary=dict(truncated=True)),
                             dict(width=640), dict(height=720), dict(fps=30), dict(duration=1)]),
                ("director", [dict(projectMatchesDuration=False), dict(audio=None), dict(duration=1)])):
            for change in changes:
                with self.subTest(section=section, change=change):
                    args = example()
                    args["report"][section].update(change)
                    self.assertEqual(measure(**args), {})
        args = example()
        args["previous"]["export"] = dict(width=640, height=800, fps=25)
        self.assertEqual(measure(**args), {})

    def test_new_title_issue_including_second_clip_in_collision_blocks_confirmation(self):
        collision = finding("title_collision", "other")
        collision["evidence"] = {"otherClipId": "card"}
        for issue in (finding("title_unsafe"), finding("title_clipped"), collision):
            with self.subTest(issue=issue):
                args = example()
                args["report"]["quality"]["issues"].append(issue)
                self.assertEqual(measure(**args), {})


if __name__ == "__main__":
    unittest.main()
