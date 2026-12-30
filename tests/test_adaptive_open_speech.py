"""Offline tests for opening-window speech timing on an edited timeline."""
import copy
from pathlib import Path
import sys
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from adaptive_open_speech import analyze


def word(start, end, text="Hey", **flags):
    return dict(start=start, end=end, text=text, **flags)


class OpeningSpeech(unittest.TestCase):
    def test_clip_to_half_open_window_and_measure_pace_over_full_window(self):
        rows = [word(-1, 0), word(-.4, .3, "Привет!"), word(4.7, 7), word(5, 6)]
        original = copy.deepcopy(rows)
        self.assertEqual(analyze(rows), dict(
            words=2, pace=.4, longestPause=4.4, accents=[0., 4.7],
            pauses=[dict(start=.3, end=4.7)]))
        self.assertEqual(rows, original)

    def test_keep_head_internal_and_tail_gaps_at_threshold(self):
        rows = [word(.45, 1.1), word(1.55, 2), word(2.449, 2.55)]
        result = analyze(rows, seconds=3)
        self.assertEqual(result["pauses"], [
            dict(start=0., end=.45), dict(start=1.1, end=1.55), dict(start=2.55, end=3.)])
        self.assertEqual(result["longestPause"], .45)
        self.assertEqual(result["accents"], [.45, 1.55])
        self.assertEqual(result["pace"], 1.)

    def test_overlapping_speakers_create_turns_without_false_silence(self):
        rows = [word(1, 1.1, speaker="B"), word(0, 3, speaker="A"),
                word(1.8, 2), word(2.3, 2.4, speaker="B"), word(3, 4, speaker="A")]
        result = analyze(rows, seconds=4)
        self.assertEqual(result["accents"], [0., 1., 3.])
        self.assertEqual(result["pauses"], [])
        self.assertEqual(result["longestPause"], 0.)
        self.assertEqual(result["pace"], 1.25)

    def test_accent_flags_breaks_and_speaker_changes_share_one_time(self):
        rows = [word(.2, .6, speaker=0), word(.7, .8, speaker=0),
                word(.8, 1.3, accent=True), word(1.4, 1.6, breakBefore=True),
                word(1.4, 1.7, speaker=1, accent=True), word(1.8, 2, speaker=0)]
        self.assertEqual(analyze(rows, seconds=2)["accents"], [.2, .8, 1.4, 1.8])

    def test_no_speech_or_only_punctuation_and_empty_intervals(self):
        for rows in ([], [word(5, 6)], [word(1, 1), word(2, 4, "…", accent=True)]):
            with self.subTest(rows=rows):
                self.assertEqual(analyze(rows), dict(
                    words=0, pace=0., longestPause=5., accents=[], pauses=[dict(start=0., end=5.)]))
        self.assertEqual(analyze([], .4)["pauses"], [])

    def test_reject_invalid_times_and_flags(self):
        for seconds in (0, -1, True, float("nan"), float("inf")):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                analyze([], seconds)
        for rows in (None, [None], [word(1, .9)], [word(False, 1)], [word(0, float("nan"))],
                     [word(.2, .4, accent="false")], [word(.3, .5, breakBefore=1)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                analyze(rows)


if __name__ == "__main__":
    unittest.main()
