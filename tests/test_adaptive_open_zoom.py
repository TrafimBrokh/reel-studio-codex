"""Opening motion respects shot boundaries and existing editorial decisions."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import adaptive_open_zoom as zoom
from project import FRAME_RATES, validate


def project():
    base = dict(id="speaker", kind="video", track=0, path="speaker.mp4",
                at=2, offset=.1, duration=4, volume=.85)
    return dict(version=2, fps=30, clips=[base])


class AdaptiveOpenZoomTests(unittest.TestCase):
    def test_checked_to_raw_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder).resolve()/"speaker.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=80x96:d=5",
                            "-c:v", "libx264", source], check=True)
            for fps in FRAME_RATES:
                with self.subTest(fps=fps):
                    raw = project()
                    raw["fps"] = fps
                    raw["clips"][0].update(path=str(source), notes="retain")
                    checked = validate(raw, folder)
                    before = deepcopy(checked)
                    request = zoom.suggest(checked, at=4.15, duration=1)
                    self.assertEqual(checked, before)
                    self.assertNotIn(source.name, json.dumps(request))
                    self.assertTrue(zoom.apply(raw, json.loads(json.dumps(request))))
                    updated = validate(raw, folder)["clips"][0]
                    self.assertEqual(raw["clips"][0]["notes"], "retain")
                    keys = updated["keyframes"]
                    self.assertEqual(keys, request["keyframes"])
                    self.assertEqual([k["scale"] for k in keys], [1, 1.05, 1.05, 1])
                    times = [k["t"]+updated["at"] for k in keys]
                    self.assertGreaterEqual(times[0], 4.15)
                    self.assertLess(times[-1], 5)
                    self.assertGreaterEqual(times[2]-times[1], .2-1e-9)
                    self.assertEqual(len(set(round(t*fps) for t in times)), 4)
                    self.assertFalse(zoom.apply(raw, request))

    def test_clip_local_timing_and_short_windows(self):
        raw = project()
        proposal = zoom.suggest(raw, at=3, duration=.75)
        self.assertEqual(proposal["keyframes"][0], dict(t=1, scale=1))
        self.assertTrue(zoom.apply(raw, proposal))
        proposal["keyframes"][1]["scale"] = 4
        self.assertEqual(raw["clips"][0]["keyframes"][1]["scale"], 1.05)
        for at, duration in [(2.99, 1), (4.65, 1), (3, .45), (float("nan"), 1), (3, True)]:
            self.assertIsNone(zoom.suggest(project(), at=at, duration=duration))

    def test_cut_and_overlay_conflicts(self):
        raw = project()
        raw["clips"].extend([dict(id="dialogue", track=2, kind="audio", at=0, duration=6),
                             dict(id="caption", track=3, kind="text", at=3, duration=1, caption=True)])
        proposal = zoom.suggest(raw, at=3, duration=1)
        self.assertIsNotNone(proposal)
        for kind in ("image", "video", "text"):
            changed = deepcopy(raw)
            changed["clips"].append(dict(id="insert", track=2, kind=kind, at=3.9, duration=.3))
            self.assertIsNone(zoom.suggest(changed, at=3, duration=1))
            self.assertFalse(zoom.apply(changed, proposal))
            changed["clips"][-1]["at"] = 4
            self.assertTrue(zoom.apply(changed, proposal))
        raw["clips"][0]["duration"] = 1.5
        raw["clips"].append(dict(raw["clips"][0], id="next", at=3.5))
        self.assertIsNone(zoom.suggest(raw, at=3, duration=1))

    def test_recheck_caption_placement_after_framing(self):
        raw = project()
        raw["clips"].append(dict(id="words", track=4, kind="text", at=3, duration=2,
                                 caption=True, y=.73, fontSize=19, text="Clear sky"))
        proposal = zoom.suggest(raw, at=3.1, duration=1)
        self.assertTrue(zoom.apply(deepcopy(raw), proposal))
        for edits in (dict(y=.4), dict(text="New line"), dict(fontSize=55), dict(at=4.5)):
            changed = deepcopy(raw)
            changed["clips"][1].update(edits)
            self.assertFalse(zoom.apply(changed, proposal))

    def test_reject_stale_or_tampered_proposal_without_edits(self):
        proposal = zoom.suggest(project(), at=3, duration=.8)
        for patch in [dict(keyframes=[dict(t=1, volume=.5)]), dict(scale=1.2),
                      dict(x=.6), dict(effect="mono"), dict(brightness=.1), dict(mask="circle"),
                      dict(locked=True), dict(fadeOut=.25), dict(speedCurve=[1, 2]),
                      dict(offset=.7), dict(at=1), dict(duration=5), dict(path="other.mp4")]:
            raw = project()
            raw["clips"][0].update(patch)
            before = deepcopy(raw)
            self.assertFalse(zoom.apply(raw, proposal), patch)
            self.assertEqual(raw, before)
        for extra in [dict(lockedTracks=[0]), dict(trackSettings={"0": {"hidden": True}}),
                      dict(trackSettings={"0": {"locked": True}})]:
            self.assertFalse(zoom.apply(dict(project(), **extra), proposal))
        proposal["keyframes"][1]["scale"] = 1.5
        self.assertFalse(zoom.apply(project(), proposal))
        self.assertFalse(zoom.apply(project(), None))
