"""Synthetic normalized timeline coverage for opacity-only recuts."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import project
import review_rubric
from verify_recut_gap import measure


def example(kind="video"):
    clip = dict(id="base", track=0, kind=kind, path="synthetic", at=0, duration=1)
    raw = dict(version=2, width=480, height=800, fps=25,
               clips=[dict(clip, id="right", at=2), clip, dict(clip, id="mid", at=1, opacity=0)])
    with patch.object(project, "local", side_effect=str), \
            patch.object(project, "media_info", return_value=dict(kind=kind, duration=4)):
        before = project.validate(raw, Path.cwd())
    after = deepcopy(before)
    after["clips"][-1]["opacity"] = 1
    report = dict(quality=dict(project=True, width=480, height=800, fps=25, duration=3,
                               samples=75, summary=dict(truncated=False), issues=[]),
                  director=dict(projectMatchesDuration=True, duration=3, audio=False, recommendations=[]))
    prior = deepcopy(report)
    prior["quality"]["issues"].append(dict(code="visual_gap", start=1., end=2.,
                                           severity="warning", message="Gap"))
    previous = review_rubric.synthesize(prior)
    edit = dict(fix=previous["fixes"][0]["id"], clip="mid", op="opacity", value=1)
    return dict(before=before, after=after, report=report, previous=previous, plan=dict(edits=[edit]))


class VerifyGap(unittest.TestCase):
    @patch.object(project, "media_info", return_value={"alpha": False})
    def test_whole_gap_restored(self, info):
        for kind in ("video", "image"):
            args = example(kind)
            key = args["previous"]["fixes"][0]["id"]
            self.assertEqual(measure(**args), {key: dict(code="visual_gap", start=1, end=2,
                                                         before=0, after=1)})

    def test_transparency_and_blank_decoded_frames_are_inconclusive(self):
        from PIL import Image
        args = example()
        with patch.object(project, "media_info", return_value={"alpha": True}):
            self.assertEqual(measure(**args), {})
        frames = [Image.new("L", (10, 10), 120) for _ in range(75)]
        for image in frames:
            image.putpixel((1, 2), 230)
        with patch.object(project, "media_info", return_value={"alpha": False}), \
                patch("visual_qa._frames", return_value=frames):
            proof, = measure(**args, movie="fixture").values()
            self.assertEqual(proof["frames"], 25)
            frames[49] = Image.new("L", (10, 10), 120)
            self.assertEqual(measure(**args, movie="fixture"), {})

    def test_partial_gap_or_nonstatic_picture_stays_open(self):
        for fields in (dict(duration=.96), dict(at=1.04), dict(mask="ellipse"), dict(x=.75),
                       dict(fadeIn=.2), dict(keyframes=[dict(t=.5, opacity=0)])):
            args = example()
            for stage in ("before", "after"):
                args[stage]["clips"][-1].update(fields)
            with self.subTest(fields=fields):
                self.assertEqual(measure(**args), {})
        args = example()
        args["after"]["trackSettings"] = {"0": {"hidden": True}}
        self.assertEqual(measure(**args), {})
        args = example()
        args["before"]["clips"][-1].update(track=1, opacity=1)
        args["after"]["clips"][-1]["track"] = 1
        args["before"]["trackSettings"] = {"1": {"hidden": True}}
        self.assertEqual(measure(**args), {})

    def test_reject_mismatched_prior_issue_plan_and_incomplete_review(self):
        for part, change in (("fix", dict(start=1.04)), ("fix", dict(source="manual")),
                             ("edit", dict(value=True)), ("edit", dict(clip="base")),
                             ("qa", dict(samples=0)), ("qa", dict(project=False))):
            args = example()
            row = dict(fix=args["previous"]["fixes"][0], edit=args["plan"]["edits"][0],
                       qa=args["report"]["quality"])[part]
            row.update(change)
            with self.subTest(part=part, change=change):
                self.assertEqual(measure(**args), {})
        for code in ("black", "freeze", "visual_gap"):
            args = example()
            args["report"]["quality"]["issues"].append(dict(code=code, start=1, end=1.2))
            self.assertEqual(measure(**args), {})


if __name__ == "__main__":
    unittest.main()
