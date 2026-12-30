"""Numerical reviewer edits on synthetic timelines without access to media."""
import copy
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import project
from recut_ops import apply_operations


def change(clip, op, value):
    return {"clip": clip, "op": op, "value": value}


class RecutOperations(unittest.TestCase):
    def setUp(self):
        self.edit = dict(
            version=2, fps=25, markers=[dict(at=1, label="In")],
            trackSettings={"1": {"name": "Voice", "gain": .7}},
            clips=[
                dict(id="shot", kind="video", path="take.mov", track=0,
                     at=1, duration=2, speed=1.5, offset=4),
                dict(id="shot-2", kind="image", path="still.png", track=0, at=3, duration=1),
                dict(id="voice", kind="audio", path="voice.wav", track=1,
                     at=0, duration=4, role="voice"),
                dict(id="title", kind="text", text="Mute all; trim to 1s", track=2,
                     at=1, duration=1, custom={"tags": ["intro"]}),
            ])

    def test_scoped_trims_preserve_source_clock_and_other_tracks(self):
        before = copy.deepcopy(self.edit)
        # Half-frame ties round up. Remove 3 frames at the head and 2 at the tail.
        ops = [change("shot", "trim_start", .1), change("shot", "trim_end", .06)]
        revised = apply_operations(self.edit, ops, allowed_ids={"shot"})
        shot = revised["clips"][0]
        self.assertAlmostEqual(shot["at"], 1.12)
        self.assertAlmostEqual(shot["duration"], 1.8)
        self.assertAlmostEqual(shot["offset"], 4.18)
        self.assertEqual(shot["speed"], 1.5)
        self.assertEqual(revised["clips"][1:], before["clips"][1:])
        self.assertEqual(revised["markers"], before["markers"])
        self.assertEqual(revised["trackSettings"], before["trackSettings"])
        revised["clips"][-1]["custom"]["tags"].clear()
        revised["markers"].clear()
        self.assertEqual(self.edit, before)

    def test_snap_absolute_boundaries_before_cutting(self):
        # At 25 fps the endpoints snap to frames 0 and 3. Duration alone rounds to 2.
        self.edit["clips"][0].update(at=.019, duration=.085)
        shot = apply_operations(self.edit, [change("shot", "trim_end", .04)])["clips"][0]
        self.assertEqual(project.snap_clip(shot, 25), (0, .08))
        self.assertEqual(shot["offset"], 4)

    def test_title_trims_validate_at_each_project_frame_rate(self):
        for fps in project.FRAME_RATES:
            with self.subTest(fps=fps):
                title = dict(self.edit["clips"][-1], at=2/fps, duration=3/fps)
                edit = dict(version=2, fps=fps, clips=[title])
                ops = [change("title", "trim_end", 1/fps), change("title", "trim_start", 1/fps)]
                revised = apply_operations(edit, ops)
                self.assertNotIn("offset", revised["clips"][0])
                checked = project.validate(revised, Path.cwd())["clips"][0]
                self.assertAlmostEqual(checked["at"], 3/fps)
                self.assertAlmostEqual(checked["duration"], 1/fps)
                self.assertEqual(checked["text"], title["text"])

    def test_trim_can_leave_one_frame_but_cannot_erase_it(self):
        del self.edit["fps"]  # Project default is 30 fps.
        self.edit["clips"][2]["duration"] = .1
        ops = [change("voice", "trim_start", 2/30)]
        voice = apply_operations(self.edit, ops)["clips"][2]
        self.assertAlmostEqual(voice["duration"], 1/30)
        self.assertAlmostEqual(voice["at"], 2/30)
        self.assertAlmostEqual(voice["offset"], 2/30)
        with self.assertRaises(ValueError):
            apply_operations(self.edit, ops + [change("voice", "trim_end", 1/30)])

    def test_levels_and_composition_are_limited_to_named_fields(self):
        expected = copy.deepcopy(self.edit)
        expected["clips"][0].update(volume=2, scale=.05)
        expected["clips"][1].update(scale=5, opacity=0)
        expected["clips"][2].update(volume=0)
        expected["clips"][3].update(x=0, y=1, opacity=.8)
        ops = [change("shot", "volume", 2), change("shot", "scale", .05),
               change("shot-2", "scale", 5), change("shot-2", "opacity", 0),
               change("voice", "volume", 0), change("title", "x", 0),
               change("title", "y", 1), change("title", "opacity", .8)]
        self.assertEqual(apply_operations(self.edit, ops), expected)

    def test_scope_and_identity_fail_closed(self):
        before = copy.deepcopy(self.edit)
        first = change("shot", "volume", .7)
        for scope in ([], ["shot-2"], ["shot", "unknown"], ["shot", "shot"],
                      "shot", {"shot": True}):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                apply_operations(self.edit, [first], allowed_ids=scope)
        with self.assertRaises(ValueError):
            apply_operations(self.edit, [first, change("shot-2", "x", .1)], allowed_ids=["shot"])
        self.assertEqual(self.edit, before)
        for invalid in ("shot", "", "  ", "x\ny", "a" * 129, 1, []):
            edit = copy.deepcopy(self.edit)
            edit["clips"][1]["id"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                apply_operations(edit, [first])

    def test_reject_untrusted_payloads_and_partial_edits(self):
        before = copy.deepcopy(self.edit)
        first = change("voice", "volume", .4)
        for bad in (None, {}, [], "mute", {"clip": "shot", "op": "x"},
                    dict(first, value=.6), dict(change("shot", "x", .4), path="other.mov"),
                    change("unknown", "y", .4), change(["shot"], "scale", 1),
                    change("shot", ["scale"], 1), change("shot", "path", "other.mov"),
                    change("title", "text", "delete all"), change("shot", "speed", 2)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                apply_operations(self.edit, [first, bad])
            self.assertEqual(self.edit, before)

    def test_operation_count_and_container(self):
        title = self.edit["clips"][-1]
        self.edit["clips"] = [dict(title, id=str(i)) for i in range(65)]
        ops = [change(str(i), "opacity", .3) for i in range(65)]
        revised = apply_operations(self.edit, ops[:64])
        self.assertEqual(sum("opacity" in c for c in revised["clips"]), 64)
        for bad in (None, [], ops[0], ops):
            with self.subTest(count=len(bad) if bad else 0), self.assertRaises(ValueError):
                apply_operations(self.edit, bad)

    def test_numeric_domains_and_media_compatibility(self):
        for op, invalid in {"volume": (-.01, 2.01), "scale": (.049, 5.01),
                            "opacity": (-.01, 1.01), "x": (-.01, 1.01), "y": (-.01, 1.01),
                            "trim_start": (0, .01, 2), "trim_end": (-1, .01, 3)}.items():
            for value in (*invalid, True, "0.5", None, float("nan"), float("inf")):
                with self.subTest(op=op, value=value), self.assertRaises(ValueError):
                    apply_operations(self.edit, [change("shot", op, value)])
        for clip, op in (("voice", "opacity"), ("voice", "scale"), ("voice", "x"),
                         ("voice", "y"), ("title", "volume"), ("shot-2", "volume")):
            with self.subTest(clip=clip, op=op), self.assertRaises(ValueError):
                apply_operations(self.edit, [change(clip, op, .2)])

    def test_animated_fields_and_rendered_effects(self):
        shot = self.edit["clips"][0]
        shot["keyframes"] = [dict(t=1, x=.7)]
        revised = apply_operations(self.edit, [change("shot", "volume", .3)])
        self.assertEqual(revised["clips"][0]["keyframes"], shot["keyframes"])
        for op in ("x", "trim_start", "trim_end"):
            with self.subTest(op=op), self.assertRaises(ValueError):
                apply_operations(self.edit, [change("shot", op, .5)])
        del shot["keyframes"]
        for field in ("fadeIn", "fadeOut", "speedCurve", "audioFx"):
            shot[field] = .2 if field.startswith("fade") else {"rendered": "take.mov"}
            for op in ("trim_start", "trim_end"):
                with self.subTest(field=field, op=op), self.assertRaises(ValueError):
                    apply_operations(self.edit, [change("shot", op, .5)])
            del shot[field]

    def test_protected_clips_and_tracks(self):
        for protection in ({"effect": "blur"}, {"adjustmentCache": True}, {"locked": True}):
            edit = copy.deepcopy(self.edit)
            edit["clips"][0].update(protection)
            for op in ("opacity", "x", "trim_end"):
                with self.subTest(protection=protection, op=op), self.assertRaises(ValueError):
                    apply_operations(edit, [change("shot", op, .1)])
        for locks in ({"lockedTracks": [0]}, {"trackSettings": {"0": {"locked": True}}}):
            edit = dict(self.edit, **locks)
            with self.subTest(locks=locks), self.assertRaises(ValueError):
                apply_operations(edit, [change("shot", "volume", 0)])
            revised = apply_operations(edit, [change("voice", "volume", .7)])
            self.assertEqual(revised["clips"][2]["volume"], .7)

    def test_reject_invalid_timeline_clock(self):
        for bad in (dict(version=1), dict(version=2.0), dict(fps=25.0), dict(fps=0),
                    dict(fps=27), dict(clips=None)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                apply_operations(dict(self.edit, **bad), [change("shot", "trim_end", .2)])
        for bad in (dict(track=True), dict(track=32), dict(at=-1), dict(duration=float("nan")),
                    dict(speed=0), dict(offset=-1)):
            edit = copy.deepcopy(self.edit)
            edit["clips"][0].update(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                apply_operations(edit, [change("shot", "trim_start", .2)])


if __name__ == "__main__":
    unittest.main()
