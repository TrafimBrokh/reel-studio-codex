"""Private full speech evidence, using only local fixtures and a mock recognizer."""
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import competitor_speech as speech


class CompetitorTranscript(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "output"
        self.out.mkdir()
        self.clip = self.root / "clip.mp4"
        self.clip.touch()
        model = self.root / "models/base"
        model.mkdir(parents=True)
        for name in ("model.bin", "tokenizer.json", "config.json"):
            (model / name).touch()
        data = patch.multiple(speech.transcribe, DATA=self.root, SPEECH=self.root / "speech")
        data.start()
        self.addCleanup(data.stop)
        run = patch.object(speech.subprocess, "run")
        self.run = run.start()
        self.addCleanup(run.stop)

    def test_srt_keeps_late_cues_private_and_opening_unchanged(self):
        srt = self.root / "source.srt"
        srt.write_text("1\n00:00:02,999 --> 00:00:03,780\nПервая\nстрока.\n\n"
                       "2\n00:00:11,020 --> 00:00:12,500\nВторая.\n", encoding="utf-8")
        entry = dict(clip=self.clip, transcript=srt)
        opener, info = speech.full_speech(entry, self.out, "row-1")
        self.assertEqual(opener, speech.opening(entry, self.out, "row-1"))
        self.assertEqual((opener["text"], opener["end"]), ("Первая строка.", 3.78))
        self.assertEqual(info, dict(file="row-1.transcript.json", source="transcript", note=None, cue_count=2))
        path = self.out / info["file"]
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), [
            dict(start=2.999, end=3.78, text="Первая строка."),
            dict(start=11.02, end=12.5, text="Вторая.")])
        self.run.assert_not_called()

    def test_late_words_are_evidence_even_without_an_opening(self):
        path = self.root / "words.json"
        words = [dict(start=3, end=3.000015, text="Late"), dict(start=20, end=21, text="End.")]
        path.write_text(json.dumps(words))
        entry = dict(transcript=path)
        opener, info = speech.full_speech(entry, self.out, "row-2")
        self.assertEqual(opener["text"], "")
        self.assertTrue(opener["note"])
        target = self.out / info["file"]
        path.write_text(json.dumps(words[1:]))
        with self.assertRaises(FileExistsError):
            speech.full_speech(entry, self.out, "row-2")
        self.assertEqual(json.loads(target.read_text()), words)
        with self.assertRaises(ValueError):
            speech.full_speech(entry, self.out, "../escape")
        self.run.assert_not_called()

    def test_bad_late_cue_prevents_partial_evidence_or_fallback(self):
        path = self.root / "words.json"
        path.write_text(json.dumps([dict(start=0, end=1, text="Start"), dict(start=9, end=8, text="Bad")]))
        with self.assertRaisesRegex(ValueError, "Invalid transcript"):
            speech.full_speech(dict(transcript=path, clip=self.clip), self.out, "row-3")
        self.assertEqual(list(self.out.iterdir()), [])
        self.run.assert_not_called()

    def test_write_failure_removes_only_the_new_file(self):
        path = self.root / "words.json"
        path.write_text(json.dumps([dict(start=0, end=1, text="Start")]))
        entry = dict(transcript=path)
        with patch.object(speech.json, "dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                speech.full_speech(entry, self.out, "row-1")
        self.assertEqual(list(self.out.iterdir()), [])
        target = self.out / "row-1.transcript.json"
        target.symlink_to(path)
        with self.assertRaises(FileExistsError):
            speech.full_speech(entry, self.out, "row-1")
        self.assertTrue(target.is_symlink())
        self.assertTrue(path.is_file())

    @staticmethod
    def write_wav(path, seconds):
        with wave.open(str(path), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            file.writeframes(b"\x00\x00" * (16000 * seconds))

    def test_one_offline_pass_for_both_opening_and_full_speech(self):
        words = [dict(start=0.1, end=1, text="Start"), dict(start=9, end=10, text="End.")]

        def fake_process(command, **options):
            self.assertGreater(options["timeout"], 0)
            self.assertEqual(options["env"]["HF_HUB_OFFLINE"], "1")
            if command[0] == "ffmpeg":
                self.assertEqual(command[command.index("-protocol_whitelist") + 1], "file")
                self.assertEqual(command[command.index("-t") + 1], "601")
                self.write_wav(command[-1], 10)
            else:
                self.assertEqual(command[command.index("--language") + 1], "en")
                path = Path(command[command.index("--words") + 1])
                self.assertIn(self.out.resolve(), path.parents)
                path.write_text(json.dumps(words))

        self.run.side_effect = fake_process
        opener, info = speech.full_speech(dict(clip=self.clip), self.out, "row-4", "en")
        self.assertEqual(self.run.call_count, 2)
        self.assertEqual((opener["text"], info["source"], info["cue_count"]), ("Start", "whisper", 2))
        self.assertTrue(info["note"])
        path = self.out / info["file"]
        self.assertEqual(list(self.out.iterdir()), [path])
        self.assertEqual(json.loads(path.read_text()), words)

    @patch.object(speech, "MAX_AUDIO_SECONDS", 1)
    def test_excess_audio_never_passes_for_a_full_transcript(self):
        self.run.side_effect = lambda cmd, **kwargs: self.write_wav(cmd[-1], 2)
        opener, info = speech.full_speech(dict(clip=self.clip), self.out, "row-5")
        self.assertEqual(self.run.call_count, 1)
        self.assertEqual((opener["source"], info["file"], info["cue_count"]), ("missing", None, 0))
        self.assertIn("exceeds", info["note"])
        self.assertEqual(list(self.out.iterdir()), [])

    def test_missing_and_failed_recognition_do_not_leak_paths(self):
        self.run.side_effect = subprocess.TimeoutExpired(str(self.clip), timeout=1)
        for entry in ({}, dict(clip=self.clip)):
            opener, info = speech.full_speech(entry, self.out, "row-6")
            self.assertEqual((opener["text"], info["source"], info["file"], info["cue_count"]),
                             ("", "missing", None, 0))
            self.assertTrue(info["note"])
            self.assertNotIn(str(self.root), info["note"])
        self.assertIn("timed out", info["note"])
        self.assertEqual(list(self.out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
