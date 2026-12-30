"""Exercise talking-head cutaway placement without probing any media."""
import copy
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from talking_head_plan import plan


def project(seconds=18, fps=25):
    speaker = dict(id="speaker", kind="video", path=str(Path("speaker.mp4").resolve()),
                   track=0, at=0, duration=seconds, offset=0, speed=1, volume=1)
    return dict(version=2, fps=fps, clips=[speaker])


def word(at, text):
    return dict(start=at, end=at+.2, text=text)


def shot(label, filename=None, start=1, duration=3):
    return dict(id=label, path=str(Path(filename or f"{label}.mov").resolve()),
                start=start, end=start+duration, at=start+duration/2,
                labels=[label], speech="", ocr="", actions=[])


class TalkingHeadPlanTests(unittest.TestCase):
    def test_keyword_and_filename_onsets_snap_to_the_edit_clock(self):
        project_data = project()
        words = [word(2, "This"), word(2.4, "is"), word(3.03, "Coffee!"), word(10.77, "bridge")]
        scenes = [shot("coffee", "a.mov"), shot("river", "bridge.mov", start=7)]
        original = copy.deepcopy((project_data, words, scenes))
        report = {}
        inserts = plan(project_data, words, scenes, report, track=2)
        self.assertEqual((project_data, words, scenes), original)
        self.assertEqual(report["mode"], "talking-head")
        self.assertEqual(report["inserted"], 2)
        self.assertEqual([c["evidence"] for c in report["cues"]], ["visual", "filename"])
        self.assertEqual([c["at"] for c in inserts], [3.04, 10.76])
        for clip, scene in zip(inserts, scenes):
            self.assertEqual((clip["kind"], clip["track"], clip["volume"]), ("video", 2, 0))
            self.assertEqual(clip["path"], scene["path"])
            self.assertGreater(clip["duration"], 0)
            self.assertGreaterEqual(clip["offset"], scene["start"])
            self.assertLessEqual(clip["offset"]+clip["duration"], scene["end"]+1e-8)

    def test_filename_cannot_shadow_an_equivalent_visual_label(self):
        scenes = [shot("river", "Coffee.mov"), shot("coffee", "observed.mov")]
        for order in (scenes, scenes[::-1]):
            report = {}
            clips = plan(project(), [word(4, "coffee")], order, report)
            self.assertEqual([c["path"] for c in clips], [scenes[1]["path"]])
            self.assertEqual([c["evidence"] for c in report["cues"] if "clip" in c], ["visual"])

    def test_unmatched_speech_keeps_the_speaker(self):
        report = {}
        self.assertEqual(plan(project(), [word(3, "the"), word(6, "airport")],
                              [shot("coffee")], report), [])
        self.assertEqual(report["inserted"], 0)
        self.assertEqual(report["coverage"]["longGaps"], [dict(at=0, duration=18)])

    def test_half_frame_ties_follow_the_editor_rounding_rule(self):
        for fps in (24, 25, 30, 50, 60):
            with self.subTest(fps=fps):
                cue = word(4+.5/fps, "ocean")
                clips = plan(project(fps=fps), [cue], [shot("ocean")], {})
                self.assertEqual([c["at"] for c in clips], [(4*fps+1)/fps])

    def test_speaker_bookends_even_with_rapid_opening(self):
        scenes = [shot("coffee"), shot("mountain"), shot("ocean"), shot("forest")]
        words = [word(2.8, "coffee"), word(4, "mountain"), word(10, "ocean"), word(11.4, "forest")]
        for rapid in (False, True):
            with self.subTest(rapid=rapid):
                clips = plan(project(12), words, scenes, {}, rapid=rapid)
                self.assertIn(4, [c["at"] for c in clips])
                for clip in clips:
                    self.assertGreaterEqual(clip["at"], 3)
                    self.assertLessEqual(clip["at"]+clip["duration"], 11)

    def test_distinct_scenes_from_one_file_are_still_a_repeat(self):
        scenes = [shot("coffee", "morning.mov"), shot("bread", "morning.mov", start=6),
                  shot("forest", "trail.mov")]
        words = [word(3, "coffee"), word(7, "bread"), word(13, "forest")]
        clips = plan(project(), words, scenes, {})
        self.assertCountEqual([c["path"] for c in clips], [scenes[0]["path"], scenes[2]["path"]])

    def test_existing_video_at_the_same_layer_blocks_an_insert(self):
        edit = project()
        edit["clips"].append(dict(edit["clips"][0], id="manual", track=1, at=3, duration=2,
                                  path=str(Path("manual.mp4").resolve()), volume=0))
        clips = plan(edit, [word(3.4, "coffee"), word(9, "ocean")], [shot("coffee"), shot("ocean")], {})
        self.assertEqual([c["at"] for c in clips], [9])

    def test_overlapping_layers_spend_the_coverage_budget_once(self):
        edit = project(20, fps=30)
        for track in (1, 2):
            edit["clips"].append(dict(edit["clips"][0], id=f"manual-{track}", track=track,
                                      at=4, duration=7.5, volume=0,
                                      path=str(Path(f"manual-{track}.mp4").resolve())))
        words = [word(13, "coffee"), word(16, "ocean")]
        clips = plan(edit, words, [shot("coffee"), shot("ocean")], {})
        self.assertEqual([c["at"] for c in clips], [13, 16])
        self.assertLessEqual(7.5+sum(c["duration"] for c in clips), 10)

    def test_rapid_only_relaxes_spacing_at_the_start(self):
        labels = ["coffee", "bread", "mountain", "ocean"]
        words = [word(at, label) for at, label in zip((3, 4.2, 8, 9.2), labels)]
        scenes = [shot(label, duration=1) for label in labels]
        regular = plan(project(), words, scenes, {})
        rapid = plan(project(), words, scenes, {}, rapid=True)
        self.assertEqual(sum(c["at"] < 7 for c in regular), 1)
        self.assertEqual(sum(c["at"] < 7 for c in rapid), 2)
        self.assertEqual(sum(c["at"] >= 7 for c in rapid), 1)

    def test_coverage_budget_is_distributed_across_the_edit(self):
        labels = ("coffee bread mountain ocean forest tree bicycle beach street kitchen "
                  "chart bottle house apple sunset phone pizza water snow chicken").split()
        scenes = [shot(label) for label in labels]
        words = [word(2+3*i, label) for i, label in enumerate(labels)]
        for intimate, maximum in ((False, 30), (True, 15)):
            with self.subTest(intimate=intimate):
                clips = plan(project(60, fps=30), words, scenes, {}, intimate=intimate)
                self.assertLessEqual(sum(c["duration"] for c in clips), maximum+1e-8)
                self.assertTrue(any(c["at"] < 15 for c in clips))
                self.assertTrue(any(c["at"] >= 45 for c in clips))
                for left, right in zip(clips, clips[1:]):
                    self.assertGreaterEqual(right["at"]-left["at"]-left["duration"], 1-1e-8)


if __name__ == "__main__":
    unittest.main()
