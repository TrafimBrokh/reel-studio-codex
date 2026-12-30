"""Offline evidence checks for the first three seconds of a competitor clip."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import competitor_speech


class CompetitorSpeech(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "output"
        self.out.mkdir()
        self.clip = self.root / "clip.mp4"
        self.clip.touch()
        data = patch.object(competitor_speech.transcribe, "DATA", self.root)
        data.start()
        self.addCleanup(data.stop)
        run = patch.object(competitor_speech.subprocess, "run")
        self.run = run.start()
        self.addCleanup(run.stop)

    def transcript(self, filename, content):
        path = self.root / filename
        path.write_text(content, encoding="utf-8")
        return path

    def test_srt_takes_precedence_and_keeps_crossing_cue(self):
        path = self.transcript("captions.srt",
            "1\r\n00:00:00,150 --> 00:00:01,000\r\nСмотри\r\nсюда!\r\n\r\n"
            "2\r\n00:00:02,999 --> 00:00:03,500\r\nПочему?\r\n\r\n"
            "3\r\n00:00:04,000 --> 00:00:05,000\r\nПоздно.\r\n")
        result = competitor_speech.opening({"clip": self.clip, "transcript": path}, self.out, "one")
        self.run.assert_not_called()
        self.assertEqual(result["source"], "transcript")
        self.assertEqual(result["text"], "Смотри сюда! Почему?")
        self.assertEqual((result["start"], result["end"]), (0.15, 3.5))

    def test_words_cutoff_and_late_only(self):
        words = [{"start": 0.1, "end": 0.1, "text": "Watch!"},
                 {"start": 3, "end": 3.5, "text": "Later."}]
        path = self.transcript("words.json", json.dumps(words))
        result = competitor_speech.opening({"transcript": path}, self.out, "one")
        self.assertEqual(result["text"], "Watch!")
        self.assertEqual((result["start"], result["end"]), (0.1, 0.1))
        late = self.transcript("late.json", json.dumps(words[1:]))
        result = competitor_speech.opening({"transcript": late}, self.out, "two")
        self.assertEqual(result["source"], "transcript")
        self.assertEqual((result["text"], result["start"], result["end"]), ("", None, None))
        self.assertTrue(result["note"])

    def test_bad_transcripts_do_not_disclose_path_or_fall_back_to_whisper(self):
        def word(start, end):
            return dict(start=start, end=end, text="Watch!")

        invalid = [("broken.srt", "1\ninvalid --> 00:00:01,000\nWatch!\n"), ("bad.json", "{"),
                   ("joined.srt", "1\n00:00:00,000 --> 00:00:01,000\nWatch!"
                    "\n2\n00:00:01,000 --> 00:00:02,000\nNext\n")]
        for rows in ([], [word(-1, 1)], [word(2, 1)], [word(float("nan"), 1)],
                     [word(2, 3), word(0, 1)], [dict(word(0, 1), text=" ")]):
            invalid.append(("words.json", json.dumps(rows)))
        for filename, content in invalid:
            with self.subTest(content=content):
                path = self.transcript(filename, content)
                with self.assertRaises(ValueError) as error:
                    competitor_speech.opening({"clip": self.clip, "transcript": path}, self.out, "one")
                self.assertNotIn(str(self.root), str(error.exception))
        self.run.assert_not_called()

    def test_local_recognition_obeys_same_cutoff(self):
        model = self.root / "models/base"
        model.mkdir(parents=True)
        for name in ("model.bin", "tokenizer.json", "config.json"):
            (model / name).touch()

        def fake_process(command, **options):
            self.assertGreater(options["timeout"], 0)
            if command[0] == "ffmpeg":
                self.assertEqual(command[command.index("-protocol_whitelist") + 1], "file")
                self.assertEqual(command[command.index("-t") + 1], "6")
                Path(command[-1]).touch()
            else:
                self.assertEqual(command[command.index("--language") + 1], "en")
                words = Path(command[command.index("--words") + 1])
                self.assertIn(self.out.resolve(), words.resolve().parents)
                words.write_text(json.dumps([dict(start=0.2, end=1, text="Ready?"),
                                             dict(start=3, end=4, text="Later.")]))

        self.run.side_effect = fake_process
        result = competitor_speech.opening({"clip": self.clip}, self.out, "one", "en")
        self.assertEqual(self.run.call_count, 2)
        self.assertEqual(list(self.out.iterdir()), [])
        self.assertEqual((result["source"], result["text"]), ("whisper", "Ready?"))
        self.assertEqual((result["start"], result["end"]), (0.2, 1))

    def test_no_model_reports_missing_evidence(self):
        result = competitor_speech.opening({"clip": self.clip}, self.out, "one")
        self.run.assert_not_called()
        self.assertEqual((result["source"], result["text"]), ("missing", ""))
        self.assertIsNone(result["start"])
        self.assertIsNone(result["end"])
        self.assertTrue(result["note"])


if __name__ == "__main__":
    unittest.main()
