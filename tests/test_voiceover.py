"""Generate speech to files only, without using an output device."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import voiceover
from project import validate


class Voiceover(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="voice test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_safety(self):
        src = self.root/"test.srt"
        src.write_text("00:00:00,000 --> 00:00:02,000\nOpen\n\n00:00:01,000 --> 00:00:03,000\nClose\n")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            voiceover.cues(src)
        src.write_text("00:00:00,000 --> 00:00:01,000\n[[rate 100]]\n")
        with self.assertRaisesRegex(ValueError, "control"):
            voiceover.cues(src)
        with self.assertRaises(FileExistsError):
            voiceover.make(src, self.root)

    @unittest.skipUnless(sys.platform == "darwin", "Requires macOS system voices")
    def test_script_and_timed_audio(self):
        src = self.root/"voice script.txt"
        src.write_text("Good morning.")
        first = self.root/"first"
        voiceover.make(src, first, language="en-US", rate=165)
        original = {"version": 2, "name": "Sample", "clips": [
            {"id": "voice-1", "track": 0, "kind": "audio", "at": 0, "duration": .2,
             "path": "first/voiceover.wav", "volume": .2}
        ]}
        p = self.root/"old.json"
        p.write_text(json.dumps(original))
        timed = self.root/"speech.srt"
        timed.write_text("1\n00:00:00,500 --> 00:00:02,000\nHello.\n\n"
                         "2\n00:00:02,500 --> 00:00:04,000\nGoodbye.\n")
        out = self.root/"new folder"/"second"
        response = voiceover.make(timed, out, project=p, at=.5, language="en")
        self.assertEqual(response["cues"], 2)
        data = json.loads((out/"project.json").read_text())
        clips = validate(data, out)["clips"]
        self.assertEqual([c["at"] for c in clips], [0, 1, 3])
        self.assertEqual([c["track"] for c in clips], [0, 1, 1])
        self.assertEqual([c["offset"] for c in clips[1:]], [.5, 2.5])
        self.assertEqual(Path(clips[0]["path"]), (first/"voiceover.wav").resolve())
        self.assertEqual(json.loads(p.read_text()), original)
        with wave.open(str(out/"voiceover.wav")) as audio:
            self.assertEqual((audio.getframerate(), audio.getnframes()), (48000, 192000))
            for _ in range(2):
                self.assertFalse(any(audio.readframes(24000)))
                self.assertTrue(any(audio.readframes(72000)))
