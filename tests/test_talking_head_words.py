"""Word-level timing and literal EN/RU cutaway cues, with no recognition model."""
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from talking_head_words import match_keywords, read_timed_words


def words(*tokens):
    return [dict(text=t, start=i/4, end=i/4+.2) for i, t in enumerate(tokens)]


class Timings(unittest.TestCase):
    def test_native_preserves_metadata_and_rounded_times(self):
        item = dict(text="  Hi! ", start=.9, end=.9, speaker=2, accent=True)
        self.assertEqual(read_timed_words([item]), [dict(item, text="Hi!")])
        self.assertEqual(item["text"], "  Hi! ")

    def test_whisperx_prefers_flat_word_segments_without_mutating(self):
        token = dict(word=" World.", start=.32, end=.5, score=.91, speaker="A")
        raw = dict(word_segments=[token], segments=[dict(words=[token])])
        self.assertEqual(read_timed_words(raw), [
            dict(text="World.", start=.32, end=.5, score=.91, speaker="A")])
        self.assertEqual(token["word"], " World.")
        self.assertNotIn("text", token)

    def test_whisperx_nested_segment_speakers_and_word_override(self):
        raw = dict(segments=[
            dict(speaker="A", words=[dict(word="Кофе", start=1.2, end=1.3)]),
            dict(speaker="B", words=[dict(word="чай", start=1.4, end=2, speaker="C")])])
        self.assertEqual(read_timed_words(raw), [
            dict(text="Кофе", start=1.2, end=1.3, speaker="A"),
            dict(text="чай", start=1.4, end=2, speaker="C")])

    def test_reject_partial_or_malformed_alignments(self):
        bad = [None, [], {}, [None], dict(segments={}), dict(word_segments=[]),
               dict(segments=[dict(start=0, end=1, text="Hi")]),
               dict(segments=[dict(words=[{}])]), dict(word_segments=[None]),
               dict(word_segments=[dict(word="Hi", start=1)]),
               dict(segments=[dict(words=[dict(word="Hi", start=0, end=1),
                                          dict(word="there")])]),
               dict(word_segments=[dict(word="ice cream", start=0, end=1)]),
               words("Hi", "there")[::-1]]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_timed_words(raw)

    def test_reject_bad_word_fields(self):
        token = dict(text="Hi", start=.5, end=1.)
        for change in (dict(start=True), dict(start="0"), dict(start=-1), dict(end=.49),
                       dict(end=86401), dict(end=float("nan")), dict(start=float("inf")),
                       dict(score=float("nan")), dict(text=" "), dict(text="two\twords"), dict(text=1),
                       dict(text="x\0y"), dict(breakBefore=1), dict(accent="false")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                read_timed_words([dict(token, **change)])


class Keywords(unittest.TestCase):
    def test_phrase_spans_original_words_and_outranks_prefix(self):
        rows = words("Now", "«Iced", "COFFEE!»", "iced")
        labels = ["iced", "Iced Coffee", "Iced Coffee"]
        matches = match_keywords(rows, labels)
        self.assertEqual(matches[0], dict(index=1, start=.25, end=.7, keyword="Iced Coffee",
                                          text="«Iced COFFEE!»", score=2))
        self.assertEqual([(h["index"], h["keyword"]) for h in matches[1:]],
                         [(1, "iced"), (3, "iced")])

    def test_unicode_tokens_and_punctuation_keep_original_rows(self):
        rows = words("«Ёлка»,", "кофе́", "Wi-Fi", "Ｃａｍｅｒａ", "O’Reilly")
        labels = ["елка", "КОФЕ", "wi fi", "camera", "O'Reilly"]
        hits = match_keywords(rows, labels)
        self.assertEqual([x["keyword"] for x in hits], labels)
        self.assertEqual([x["text"] for x in hits], [x["text"] for x in rows])

    def test_ignore_filler_only_labels_and_require_whole_tokens(self):
        rows = words("I’m", "in", "the", "AI", "chair", "и", "это", "домик")
        labels = ["", "!", "I’m", "in the", "и", "это", "дом", "air", "ai"]
        self.assertEqual([m["index"] for m in match_keywords(rows, labels)], [3])

    def test_internal_stopwords_are_required_but_do_not_increase_score(self):
        hits = match_keywords(words("cup", "of", "tea"), ["cup tea", "cup of tea"])
        self.assertEqual([(h["keyword"], h["score"]) for h in hits], [("cup of tea", 2)])

    def test_no_phrases_across_sentence_pause_edit_or_speaker(self):
        rows = words("red", "fox")
        for changed in (words("red.»", "fox"), [rows[0], dict(rows[1], start=1, end=2)],
                        [rows[0], dict(rows[1], breakBefore=True)],
                        [dict(rows[0], speaker="A"), dict(rows[1], speaker="B")]):
            with self.subTest(changed=changed):
                self.assertEqual(match_keywords(changed, ["red fox"]), [])

    def test_different_clips_can_have_equivalent_keyword_spellings(self):
        labels = ["Iced Coffee", "ICED-COFFEE"]
        matches = match_keywords(words("iced", "coffee"), labels)
        self.assertEqual([hit["keyword"] for hit in matches], labels)

    def test_avoid_duplicate_hits_and_interpolation_with_combined_tokens(self):
        self.assertEqual(match_keywords(words("ха-ха"), ["ха", "ха"]), [
            dict(text="ха-ха", keyword="ха", start=0, end=.2, index=0, score=1)])

    def test_invalid_keyword_shape(self):
        for labels in ("coffee", [1], None):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                match_keywords(words("Coffee"), labels)


if __name__ == "__main__":
    unittest.main()
