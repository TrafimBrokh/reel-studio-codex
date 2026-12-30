"""Adaptive cutaway decisions on synthetic word timings and visual labels."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from talking_head_plan import plan

MEDIA = Path(__file__).resolve().parent/"synthetic-opening"


def word(at, text):
    return dict(start=at, end=at+.15, text=text)


def scenes(*labels):
    return [dict(id=label, path=str(MEDIA/f"take-{i}.mov"),
                 start=0, end=3, at=1.5, labels=[label], actions=[], speech="", ocr="")
            for i, label in enumerate(labels)]


class AdaptiveOpenPlanTests(unittest.TestCase):
    def setUp(self):
        speaker = dict(id="speaker", path=str(MEDIA/"speaker.mp4"), kind="video",
                       track=0, at=0, duration=12, offset=0, speed=1, volume=1)
        self.edit = dict(version=2, fps=30, clips=[speaker])
        text = ("Every morning our neighbors leave home early before sunrise and buy fresh "
                "coffee then ride their bicycle along quiet streets").split()
        self.words = [word(.1+i*.25, token) for i, token in enumerate(text)]
        self.scenes = scenes("coffee", "bicycle")

    def test_adaptation_is_opt_in(self):
        default, disabled = {}, {}
        clips = plan(self.edit, self.words, self.scenes, default)
        other = plan(self.edit, self.words, self.scenes, disabled, adaptive=False)
        self.assertEqual((clips, default), (other, disabled))
        self.assertEqual([c["at"] for c in clips], [3.1])
        self.assertFalse(default["rapidOpening"])

    def test_quick_speech_and_two_visual_matches_work_without_motion_data(self):
        before = deepcopy((self.edit, self.words, self.scenes))
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True, track=2)
        self.assertEqual((self.edit, self.words, self.scenes), before)
        self.assertEqual(report["opening"]["activity"]["status"], "unknown")
        self.assertEqual(report["opening"]["mode"], "fast")
        self.assertEqual([c["at"] for c in clips], [3.1, 4.1])
        self.assertLessEqual(clips[0]["at"]+clips[0]["duration"], clips[1]["at"])
        self.assertTrue(all(c["track"] == 2 and c["volume"] == 0 for c in clips))
        self.assertEqual([c["evidence"] for c in report["cues"]], ["visual", "visual"])

    def test_stronger_later_phrase_does_not_displace_first_cutaway(self):
        self.words[17]["text"] = "trail"
        self.scenes[1]["labels"] = ["bicycle trail"]
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True)
        self.assertEqual(report["opening"]["mode"], "fast")
        self.assertEqual([c["at"] for c in clips], [3.1, 4.1])

    def test_acceleration_preserves_speaker_bookends_and_later_spacing(self):
        self.scenes = scenes("coffee", "bicycle", "morning", "forest", "river", "sunset")
        self.words.extend([word(5.5, "forest"), word(6.5, "river"), word(11.2, "sunset")])
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True)
        self.assertEqual(report["opening"]["mode"], "fast")
        self.assertEqual([c["at"] for c in clips if c["at"] < 5], [3.1, 4.1])
        self.assertEqual(sum(c["at"] >= 5 for c in clips), 1)
        for clip in clips:
            self.assertGreaterEqual(clip["at"], 3)
            self.assertLessEqual(clip["at"]+clip["duration"], 11)

    def test_intimate_suppresses_automatic_acceleration(self):
        self.scenes = scenes("coffee", "bicycle", "ocean")
        self.words.append(word(7.2, "ocean"))
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True, intimate=True)
        self.assertIn(report["opening"]["mode"], ("calm", "steady"))
        self.assertEqual([c["at"] for c in clips], [7.2])
        self.assertLessEqual(sum(c["duration"] for c in clips), 3)

    def test_sparse_words_keep_the_speaker_unless_rapid_is_requested(self):
        words = [word(3.1, "coffee"), word(4.1, "bicycle")]
        report = {}
        clips = plan(self.edit, words, self.scenes, report, adaptive=True)
        self.assertIn(report["opening"]["mode"], ("calm", "steady"))
        self.assertEqual(clips, [])
        rapid = plan(self.edit, words, self.scenes, {}, adaptive=True, rapid=True)
        self.assertEqual([c["at"] for c in rapid], [3.1, 4.1])

    def test_two_matches_from_one_recording_do_not_justify_a_burst(self):
        self.scenes[1].update(path=self.scenes[0]["path"], start=3, end=6, at=4.5)
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True)
        self.assertEqual(report["opening"]["candidates"], 1)
        self.assertIn(report["opening"]["mode"], ("calm", "steady"))
        self.assertLessEqual(len(clips), 1)

    def test_filename_alone_does_not_count_as_a_second_visual_match(self):
        self.scenes[1].update(path=str(MEDIA/"bicycle.mov"), labels=[])
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True)
        self.assertEqual(report["opening"]["candidates"], 1)
        self.assertEqual(report["opening"]["mode"], "steady")
        self.assertEqual([c["at"] for c in clips], [3.1])

    def test_repeated_keyword_with_different_spelling_is_one_visual_idea(self):
        self.words[16]["text"] = "Coffee!"
        self.scenes[1]["labels"] = ["COFFEE"]
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True)
        self.assertEqual(report["opening"]["mode"], "steady")
        self.assertEqual(len(clips), 1)

    def test_authored_picture_near_five_seconds_limits_space_for_a_pair(self):
        manual = dict(self.edit["clips"][0], id="manual", path=str(MEDIA/"manual.mov"),
                      at=5, duration=3, track=2, volume=0)
        self.edit["clips"].append(manual)
        report = {}
        clips = plan(self.edit, self.words, self.scenes, report, adaptive=True)
        self.assertEqual(report["opening"]["mode"], "steady")
        self.assertEqual(len(clips), 1)
        self.assertLessEqual(clips[0]["at"] + clips[0]["duration"], 4)

    def test_pair_reserves_half_a_second_per_shot_within_remaining_budget(self):
        manual = dict(self.edit["clips"][0], id="manual", path=str(MEDIA/"manual.mov"),
                      at=6, duration=5, track=1, volume=0)
        self.edit["clips"].append(manual)
        for length, mode, count in ((5, "fast", 2), (5.1, "steady", 1)):
            with self.subTest(existing_seconds=length):
                manual["duration"] = length
                report = {}
                clips = plan(self.edit, self.words, self.scenes, report, adaptive=True)
                self.assertEqual(report["opening"]["mode"], mode)
                self.assertEqual(len(clips), count)
                self.assertTrue(all(c["duration"] >= .5 for c in clips))
                self.assertLessEqual(length+sum(c["duration"] for c in clips), 6)


if __name__ == "__main__":
    unittest.main()
