"""Check spoken-line selection and quantitative claims without rendering media."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from line_motion_facts import quantities
from line_motion_words import select


class SpokenLine(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "words.json"

    def transcript(self, rows):
        self.path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8-sig")
        return self.path

    def test_preserve_spoken_text_and_snap_absolute_times_once(self):
        path = self.transcript({"segments": [
            {"words": [dict(word="  Exports fell from", start=2.021, end=2.14),
                       dict(word="45 seconds,", start=2.15, end=2.65)]},
            {"words": [dict(text="to", start=2.779, end=3.0),
                       dict(text="18 seconds.", start=3.10, end=3.32),
                       dict(text="Next", start=4, end=4.2)]},
        ]})
        result = select(path, "exports fell from 45 seconds to 18 seconds", None,
                        ["45 seconds", "18 seconds"], 25)
        self.assertEqual(result["line"], "Exports fell from 45 seconds, to 18 seconds.")
        self.assertAlmostEqual(result["at"], 51 / 25)
        self.assertAlmostEqual(result["duration"], 41 / 25)
        self.assertEqual([round(row["cue"] * 25) for row in result["words"]], [0, 3, 18, 27])
        self.assertEqual([row["text"] for row in result["beats"]], ["45 seconds,", "18 seconds."])
        self.assertEqual([round(row["cue"] * 25) for row in result["beats"]], [3, 27])
        self.assertEqual(quantities(result["beats"], "compare"), [45, 18])

    def test_occurrence_is_one_based_and_duration_covers_full_word(self):
        path = self.transcript({"words": [dict(word="Готово!", start=1, end=1.1),
                                          dict(word="ГОТОВО.", start=4, end=5.51)]})
        for occurrence in (None, 0, True, 3):
            with self.subTest(occurrence=occurrence), self.assertRaises(ValueError):
                select(path, "готово", occurrence, [], 30)
        self.assertEqual(select(path, "готово", 1, [], 30)["duration"], 1)
        later = select(path, "готово", 2, [], 30)
        self.assertEqual((later["line"], later["at"], later["beats"]), ("ГОТОВО.", 4, []))
        self.assertAlmostEqual(later["duration"], 46 / 30)

    def test_never_split_a_merged_timing_row(self):
        path = self.transcript([dict(text="New York", start=1, end=1.4),
                                dict(text="today", start=1.6, end=1.9)])
        for line, beats in (("York today", []), ("New", []), ("New York today", ["York", "today"]),
                            ("New York today", ["New", "today"]), ("New today", [])):
            with self.subTest(line=line, beats=beats), self.assertRaises(ValueError):
                select(path, line, None, beats, 30)

    def test_require_contiguous_distinct_ordered_beats(self):
        line = "pick a cup and fill a glass"
        path = self.transcript([dict(text=word, start=i / 4, end=i / 4 + .2)
                                for i, word in enumerate(line.split())])
        for beats in (["fill", "pick"], ["pick a cup", "cup and"], ["a", "glass"],
                      ["cup", "cup"], ["pick cup", "glass"], ["pick", "missing"]):
            with self.subTest(beats=beats), self.assertRaises(ValueError):
                select(path, line, None, beats, 30)

    def test_frame_ties_allowed_for_words_only(self):
        path = self.transcript([dict(word="go", start=1, end=1.005),
                                dict(word="now", start=1.01, end=1.3)])
        result = select(path, "go now", None, [], 30)
        self.assertEqual([row["cue"] for row in result["words"]], [0, 0])
        with self.assertRaises(ValueError):
            select(path, "go now", None, ["go", "now"], 30)

    def test_normalization_must_not_change_a_number(self):
        for numeral in (".5", "–5", "-5"):
            path = self.transcript([dict(word=numeral, start=1, end=1.3),
                                    dict(word="seconds", start=1.5, end=2)])
            with self.subTest(numeral=numeral), self.assertRaises(ValueError):
                select(path, "5 seconds", None, ["5 seconds"], 30)

    def test_numeric_beats_cannot_drop_units_or_split_signs(self):
        for line in ("From 5 seconds to 8 minutes", "From . 5 to 8", "From – 5 to 8",
                     "From 5 to 8 %", "From 5 000 to 8"):
            path = self.transcript([dict(text=w, start=i / 4, end=i / 4 + .2)
                                    for i, w in enumerate(line.split())])
            with self.subTest(line=line), self.assertRaises(ValueError):
                select(path, line, None, ["5", "8"], 30, numeric=True)

    def test_reject_invalid_transcript_and_overlong_scene(self):
        first = dict(word="open", start=1, end=1.2)
        for start, end in ((.5, .8), (2, 1), (2, None), (False, 2), (2, float("nan")), (11, 11.1)):
            path = self.transcript([first, dict(word="close", start=start, end=end)])
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                select(path, "open close", None, [], 30)


class SpokenQuantities(unittest.TestCase):
    def values(self, mode, *texts):
        return quantities([dict(text=text, cue=i) for i, text in enumerate(texts)], mode)

    def test_same_unit_without_converting_the_values(self):
        self.assertEqual(self.values("compare", "0", "15"), [0, 15])
        self.assertEqual(self.values("compare", "12,25 seconds", "1.5 seconds."), [12.25, 1.5])
        self.assertEqual(self.values("compare", "45 секунд,", "1 секунда"), [45, 1])

    def test_percentages_can_drop_or_remain_unchanged(self):
        self.assertEqual(self.values("progress", "100 %", "0%"), [100, 0])
        self.assertEqual(self.values("progress", "20.5%", "20,5%"), [20.5, 20.5])

    def test_reject_incompatible_or_ambiguous_comparisons(self):
        for texts in (("2",), ("1", "2", "3"), ("0", "0"), ("1 kg", "2 km"),
                      ("1 s", "1000 ms"), ("2 GB", "2 Gb"), ("45", "18 seconds"), ("5–10", "25"),
                      ("-1", "2"), ("1,000", "2"), ("1e3", "3"), ("NaN", "3"),
                      ("1234567890123", "5"), ("total 50", "total 20")):
            with self.subTest(texts=texts), self.assertRaises(ValueError):
                self.values("compare", *texts)

    def test_progress_needs_explicit_bounded_percentages(self):
        for texts in (("10", "90"), ("1%", "2"), ("0%", "100.01%"), ("-1%", "12%")):
            with self.subTest(texts=texts), self.assertRaises(ValueError):
                self.values("progress", *texts)


if __name__ == "__main__":
    unittest.main()
