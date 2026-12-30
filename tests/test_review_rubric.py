"""Review synthesis from synthetic film_review reports, without media or model calls."""
import copy
import json
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import retention
from review_rubric import synthesize


CHECKS = ("opening", "story", "pace", "legibility", "audio", "ending")


def report():
    return dict(quality=dict(duration=8, samples=240, issues=[], summary=dict(truncated=False)),
                director=dict(duration=8, audio=True, recommendations=[], attentionType="editorial_cues"),
                faces=None, vision=None, gemini=None, frames=None, opening=None,
                retention=None, repair=None, warnings=[])


def manual(**checks):
    return dict(checks={**dict.fromkeys(CHECKS, "pass"), **checks}, notes=[])


def note(**changes):
    item = dict(id="payoff", category="ending", priority="high", start=7.5, end=8,
                issue="Last word cut off", action="Restore the end of the sentence.")
    return {**item, **changes}


class ReviewRubric(unittest.TestCase):
    def test_only_a_complete_human_review_can_mark_a_clean_cut_ready(self):
        data = report()
        result = synthesize(data)
        self.assertEqual(result["schemaVersion"], 1)
        self.assertEqual(result["duration"], 8)
        self.assertEqual(result["verdict"], "incomplete")
        self.assertEqual(result["checks"], dict.fromkeys(CHECKS, "unknown"))
        self.assertIsNone(result["priority"])
        self.assertEqual(result["fixes"], [])
        for key in CHECKS:
            with self.subTest(check=key):
                self.assertEqual(synthesize(data, manual(**{key: "unknown"}))["verdict"], "incomplete")
        self.assertEqual(synthesize(data, manual())["verdict"], "ready")

    def test_human_checks_cannot_replace_missing_technical_coverage(self):
        for summary in ({}, dict(truncated=True), dict(truncated=False, errors=1)):
            data = report()
            data["quality"]["summary"] = summary
            with self.subTest(summary=summary):
                result = synthesize(data, manual())
                self.assertEqual(result["verdict"], "incomplete")
                self.assertTrue(result["warnings"])
        data = report()
        del data["quality"]["samples"]
        self.assertEqual(synthesize(data, manual())["verdict"], "incomplete")

    def test_audio_exemption_is_explicit_and_only_for_silent_exports(self):
        data = report()
        with self.assertRaises(ValueError):
            synthesize(data, manual(audio="na"))
        data["director"]["audio"] = False
        self.assertEqual(synthesize(data, manual(audio="unknown"))["verdict"], "incomplete")
        self.assertEqual(synthesize(data, manual(audio="na"))["verdict"], "ready")

    def test_failed_check_and_blocking_note_each_require_a_recut(self):
        data = report()
        self.assertEqual(synthesize(data, manual(story="fail"))["verdict"], "recut")
        review = manual()
        review["notes"].append(note())
        before = copy.deepcopy(review)
        result = synthesize(data, review)
        self.assertEqual(review, before)
        self.assertEqual(result["verdict"], "recut")
        first = result["priority"]
        self.assertEqual(first["source"], "manual")
        self.assertTrue(first["blocking"])
        for field in ("issue", "action", "priority", "start", "end"):
            self.assertEqual(first[field], note()[field])

    def test_channel_rules_are_independent_review_requirements(self):
        data = report()
        review = dict(manual(), rules={"logo-safe": "pass", "clear-cta": "unknown"})
        self.assertEqual(synthesize(data, review)["verdict"], "incomplete")
        review["rules"]["clear-cta"] = "fail"
        result = synthesize(data, review)
        self.assertEqual(result["verdict"], "recut")
        self.assertTrue(result["priority"]["blocking"])
        self.assertEqual(result["priority"]["id"], "manual-rule-clear-cta")
        review["rules"]["clear-cta"] = "pass"
        self.assertEqual(synthesize(data, review)["verdict"], "ready")

    def test_manual_note_identity_survives_retiming_without_colliding_with_rule(self):
        review = dict(manual(), rules={"logo": "fail"}, notes=[note(id="rule-logo", start=None, end=None)])
        before = synthesize(report(), review)["fixes"]
        self.assertEqual(len({f["id"] for f in before}), 2)
        review["notes"][0].update(start=1, end=2, issue="Still missing")
        after = synthesize(report(), review)["fixes"]
        self.assertCountEqual([f["id"] for f in before], [f["id"] for f in after])

    def test_measured_error_outranks_advisory_feedback_even_when_later(self):
        data = report()
        data["quality"]["issues"] = [
            dict(code="title_clipped", clipId="caption", start=6, end=7, severity="error",
                 message="Title extends beyond the frame.", image="unrelated.jpg")]
        data["director"]["recommendations"] = [
            dict(code="slow_open", priority=4, start=0, end=3, message="Try a shorter pause.")]
        data["vision"] = dict(issues=[
            dict(code="vision_overlap", severity="warning", start=1, end=2, message="Possible overlap.")])
        data["gemini"] = dict(hasAudio=True, deleted=True, notes=[
            dict(category="sync", priority="high", start=0, end=.5,
                 issue="Late graphic", suggestion="Check timing.")])
        before = copy.deepcopy(data)
        result = synthesize(data, manual())
        self.assertEqual(before, data)
        self.assertEqual(result["verdict"], "recut")
        self.assertEqual(result["priority"], result["fixes"][0])
        first = result["priority"]
        self.assertEqual((first["source"], first["code"], first["start"]), ("quality", "title_clipped", 6))
        self.assertTrue(first["blocking"])
        others = result["fixes"][1:]
        self.assertEqual({f["source"] for f in others}, {"director", "vision", "gemini"})
        self.assertFalse(any(f["blocking"] for f in others))
        self.assertNotIn("unrelated.jpg", json.dumps(result, allow_nan=False))

    def test_unlocated_missing_line_does_not_invent_a_timecode(self):
        data = report()
        data["gemini"] = dict(hasAudio=True, deleted=True, notes=[], coverage=[
            dict(line=1, audio="missing", evidence="missing", start=None, end=None,
                 graphicTiming="unclear", cognitiveLoad="unclear", heard="", visuals="",
                 discrepancy="Missing line", suggestion="Check the script.")])
        result = synthesize(data)
        self.assertEqual(result["verdict"], "incomplete")
        fix, = result["fixes"]
        self.assertEqual(fix["source"], "gemini")
        self.assertFalse(fix["blocking"])
        self.assertIsNone(fix["start"])
        self.assertIsNone(fix["end"])

    def test_project_mismatch_preserves_errors_without_pointing_past_the_export(self):
        data = report()
        data["director"]["projectMatchesDuration"] = False
        data["quality"]["issues"] = [
            dict(code="duration_mismatch", start=0, end=8, severity="error", message="Short export"),
            dict(code="title_clipped", start=7, end=9, severity="error", message="Partial title"),
            dict(code="visual_gap", start=8.1, end=9, severity="warning", message="Off-screen gap")]
        data["repair"] = dict(after=report()["quality"])
        result = synthesize(data, manual())
        self.assertEqual(result["verdict"], "recut")
        spans = {f["code"]: (f["start"], f["end"]) for f in result["fixes"]}
        self.assertEqual(spans["title_clipped"], (7, 8))
        self.assertEqual(spans["visual_gap"], (None, None))

    def test_attention_cues_are_distinct_from_real_retention_drops(self):
        data = report()
        data["director"]["recommendations"].append(
            dict(code="attention_dip", priority=2, start=1, end=2, message="Compare the pause."))
        self.assertNotIn("retention", synthesize(data)["sources"])
        data["retention"] = retention.analyze(
            "seconds,retention_percent\n0,100\n1,100\n2,100\n3,100\n4,100\n5,74\n6,74\n7,74\n8,74\n", 8)
        result = synthesize(data)
        drop, = [f for f in result["fixes"] if f["source"] == "retention"]
        self.assertEqual((drop["start"], drop["end"]), (4, 5))
        self.assertFalse(drop["blocking"])

    def test_identical_issue_codes_keep_distinct_stable_ids_across_reordering(self):
        data = report()
        issues = data["quality"]["issues"]
        for start in (1, 5):
            issues.append(dict(code="flash", severity="warning", start=start, end=start + .1,
                               message="Check a brief flash."))

        def by_start():
            return {f["start"]: f["id"] for f in synthesize(data)["fixes"]}

        expected = by_start()
        self.assertEqual(len(set(expected.values())), 2)
        issues.reverse()
        self.assertEqual(by_start(), expected)

    def test_face_guidance_tracks_the_clip_across_edits_without_exporting_its_name(self):
        data = report()
        issue = dict(code="face_title", severity="warning", start=1, end=1.5, clipId="private-caption",
                     message="Caption over face", evidence=dict(faceBoxes=[[.1, .2, .3, .4]]))
        data["faces"] = dict(duration=8, issues=[issue])
        before = synthesize(data, manual())
        self.assertEqual(before["verdict"], "ready")
        self.assertFalse(before["priority"]["blocking"])
        self.assertNotIn("private-caption", json.dumps(before))
        self.assertNotIn("faceBoxes", json.dumps(before))
        issue.update(start=6, end=6.5)
        self.assertEqual(synthesize(data)["priority"]["id"], before["priority"]["id"])

    def test_invalid_core_cannot_be_approved_by_a_manual_pass(self):
        for bad in (None, [], {}, dict(report(), quality=None), dict(report(), director=None)):
            with self.subTest(report=bad), self.assertRaises(ValueError):
                synthesize(bad, manual())
        for duration in (False, 0, -1, "8", float("nan"), float("inf")):
            data = report()
            data["quality"]["duration"] = data["director"]["duration"] = duration
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                synthesize(data, manual())

    def test_report_sections_cannot_be_imported_from_a_longer_export(self):
        data = report()
        data["faces"] = dict(duration=10, issues=[])
        with self.assertRaises(ValueError):
            synthesize(data, manual())
        data = report()
        data["director"]["recommendations"].append(
            dict(code="quiet_hold", priority=3, start=6, end=10, message="Check the end."))
        with self.assertRaises(ValueError):
            synthesize(data, manual())

    def test_invalid_manual_input_is_rejected_instead_of_silently_discarded(self):
        for bad in ([], manual(audio=True), manual(story="na"), manual(ending="ok"),
                    dict(manual(), rules={"../rule": "pass"}), dict(manual(), rules={"logo": "na"}),
                    dict(manual(), notes=[note(), note()]), dict(manual(), notes="none")):
            with self.subTest(review=bad), self.assertRaises(ValueError):
                synthesize(report(), bad)
        for changes in (dict(id="../private"), dict(id="a"*49), dict(priority="urgent"),
                        dict(category="other"), dict(issue="  "), dict(action="a"*601),
                        dict(start=None), dict(end=None), dict(start=True), dict(start=-1),
                        dict(start=7, end=6), dict(end=8.1), dict(start=float("nan")),
                        dict(end=float("inf"))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                synthesize(report(), dict(manual(), notes=[note(**changes)]))


if __name__ == "__main__":
    unittest.main()
