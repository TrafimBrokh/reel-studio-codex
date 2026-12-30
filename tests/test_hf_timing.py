"""Verify narration cues without a renderer or a speech model."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from hf_timing import resolve


class LayerTiming(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "words.json"

    def transcript(self, data):
        self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8-sig")
        return self.path

    def test_mixed_layers_keep_order_and_share_reveals(self):
        words = self.transcript([
            dict(text="«Первые", start=4.4, end=4.7, speaker="a"),
            dict(text="ШАГИ!»", start=4.75, end=5.1),
            dict(text="Your turn.", start=5.25, end=5.75, accent=True),
        ])
        layers = [dict(anchor="turn"), dict(cue=.4), dict(anchor="первые шаги")]
        self.assertEqual(resolve(layers, words, 4, 3, 30), [38/30, .4, .4])
        self.assertEqual(layers[2], dict(anchor="первые шаги"))

    def test_local_occurrences_ignore_other_scenes(self):
        words = self.transcript({"words": [
            dict(word="Go", start=t, end=t+.25) for t in (3.9, 4, 4.25, 4.5, 7)
        ]})
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            resolve([dict(anchor="go go")], words, 4, 3, 24)
        self.assertEqual(resolve([dict(anchor="go go", occurrence=2)], words, 4, 3, 24), [.25])
        for occurrence in (True, 0, 4, 1.0, "2", None):
            with self.subTest(occurrence=occurrence), self.assertRaisesRegex(ValueError, "occurrence"):
                resolve([dict(anchor="go", occurrence=occurrence)], words, 4, 3, 24)

    def test_nested_segments_retain_per_word_timing(self):
        words = self.transcript({"segments": [
            dict(start=0, words=[dict(word=" You’re", start=1.2, end=1.4)]),
            dict(start=1.4, words=[dict(word=" ready.", start=1.6, end=2)]),
        ]})
        layers = [dict(anchor="you're ready"), dict(anchor="ready")]
        self.assertEqual(resolve(layers, words, 1, 2, 25), [.2, .6])
        with self.assertRaisesRegex(ValueError, "individual word"):
            words = self.transcript({"segments": [dict(text="you’re ready", start=0, end=2)]})
            resolve(layers, words, 1, 2, 25)

    def test_whole_words_only_and_phrase_within_window(self):
        words = self.transcript([
            dict(text="brewing", start=.1, end=.5),
            dict(text="coffee", start=.8, end=1),
            dict(text="now", start=2, end=2.2),
        ])
        for phrase in ("brew", "brewing now", "coffee now", "now", "coffee brewing"):
            with self.subTest(phrase=phrase), self.assertRaisesRegex(ValueError, "not found"):
                resolve([dict(anchor=phrase)], words, 0, 2, 30)

    def test_half_second_hold_at_odd_frame_rate(self):
        words = self.transcript([dict(text="tea", start=2.5, end=3)])
        self.assertEqual(resolve([dict(cue=1.5), dict(anchor="tea")], words, 1, 2, 25),
                         [37/25, 37/25])
        with self.assertRaisesRegex(ValueError, "cue"):
            resolve([dict(anchor="tea")], words, 1, 1.96, 25)

    def test_manual_cues_and_shape_errors(self):
        self.assertEqual(resolve([dict(cue=.25), dict(cue=0)], None, 0, 2, 30), [8/30, 0])
        for cue in (True, "1", -1, 1.51, float("nan"), float("inf")):
            with self.subTest(cue=cue), self.assertRaisesRegex(ValueError, "cue"):
                resolve([dict(cue=cue)], None, 0, 2, 30)
        for layer in (None, {}, dict(cue=0, occurrence=1), dict(cue=0, anchor="tea")):
            with self.subTest(layer=layer), self.assertRaises(ValueError):
                resolve([layer], None, 0, 2, 30)
        with self.assertRaisesRegex(ValueError, "--words"):
            resolve([dict(anchor="tea")], None, 0, 2, 30)
        with self.assertRaisesRegex(ValueError, "only with an anchor"):
            resolve([dict(cue=0)], self.path, 0, 2, 30)

    def test_validate_entire_transcript(self):
        word = dict(text="tea", start=.1, end=.5)
        for bad in [None, dict(text="tea"), dict(word, text=" "), dict(word, start=.05),
                    dict(word, start=.6), dict(word, end=True), dict(word, end=float("nan"))]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                resolve([dict(anchor="tea")], self.transcript([word, bad]), 0, 2, 30)

    def test_reject_invalid_or_oversized_file(self):
        duplicate = b'[{"text":"tea","start":1,"start":0,"end":1}]'
        for raw in (b"\xff", duplicate, b"{" * 100, b"[" * 5000, b" " * (8*1024*1024+1)):
            self.path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "--words"):
                resolve([dict(anchor="tea")], self.path, 0, 2, 30)

    def test_require_regular_transcript_file(self):
        source = self.transcript([dict(text="tea", start=0, end=.5)])
        link = self.path.with_name("link.json")
        link.symlink_to(source)
        with self.assertRaisesRegex(ValueError, "regular"):
            resolve([dict(anchor="tea")], link, 0, 2, 30)

    def test_fractional_scene_boundary(self):
        words = self.transcript([dict(text="start", start=.1, end=.2),
                                 dict(text="end", start=1.2, end=1.5)])
        self.assertEqual(resolve([dict(anchor="start")], words, .1, 1.1, 30), [0])
        with self.assertRaisesRegex(ValueError, "not found"):
            resolve([dict(anchor="end")], words, .1, 1.1, 30)

    def test_exact_onset_survives_placement_rounding(self):
        words = self.transcript({"words": [
            dict(word="ready", start=2.1, end=2.13),
            dict(word="set", start=2.13, end=2.14),
            dict(word="go", start=2.14, end=2.37),
            dict(word="outside", start=3.9, end=4),
        ]})
        layers = [dict(anchor=text) for text in ("ready", "set", "go")]
        self.assertEqual(resolve(layers, words, 2.1, 1.8, 25), [0, 0, 1/25])
        # A previous word on the same frame and a word exactly at the end stay out.
        with self.assertRaisesRegex(ValueError, "not found"):
            resolve([dict(anchor="ready")], words, 2.11, 1.8, 25)
        with self.assertRaisesRegex(ValueError, "not found"):
            resolve([dict(anchor="outside")], words, 2.1, 1.8, 25)


if __name__ == "__main__":
    unittest.main()
