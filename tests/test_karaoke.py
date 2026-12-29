"""Word timing, caption mapping and overlay pixel checks."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
from karaoke import build, on_timeline, phrases, read_words, style
from project import validate
from transcribe import word_timings


class Karaoke(unittest.TestCase):
    def test_timings(self):
        token = SimpleNamespace(start=.05, end=.5, word=" Today")
        self.assertEqual(word_timings([SimpleNamespace(words=[token])]),
                         [{"start": .05, "end": .5, "text": "Today"}])
        words = read_words([dict(start=.05, end=.06, text="Here", speaker=1),
                            dict(start=.051, end=.2, text="now", speaker=1),
                            dict(start=.2, end=.3, text="Hello", speaker=2)])
        grouped = list(phrases(words, 30, 30, 4))
        self.assertEqual([g[0]["text"] for g in grouped], ["Here now", "Hello"])
        with self.assertRaises(ValueError):
            read_words(words[::-1])
        with self.assertRaises(ValueError):
            style({"highlight": "#ffffff"})

    def test_split_cut_and_speed(self):
        source = Path(__file__).resolve()
        clip = dict(kind="audio", path=str(source), offset=1, speed=2, duration=1, at=.5, volume=1)
        words = [dict(start=0, end=.3, text="skip"), dict(start=2, end=2.2, text="keep")]
        mapped = on_timeline(words, [clip, dict(clip, volume=0)], source)
        self.assertEqual(len(mapped), 1)
        self.assertEqual(mapped[0]["start"], 1)
        self.assertAlmostEqual(mapped[0]["end"], 1.1)

    def test_active_color_and_relocation(self):
        with tempfile.TemporaryDirectory(prefix="timed words ") as folder:
            root = Path(folder)
            Image.new("RGB", (240, 320), "blue").save(root/"frame.png")
            project = root/"scene.json"
            clip = dict(kind="image", path="frame.png", id="shot", track=1, at=0, duration=1)
            project.write_text(json.dumps(dict(width=240, height=320, version=2, clips=[clip])))
            words = [dict(start=.1, end=.4, text="РИМ"), dict(start=.4, end=.8, text="МИР")]
            out = root/"new edit"
            result = build(project, words, out, {"highlight":"#FF0000","size":.12})
            data = json.loads(result.read_text())
            clips = validate(data, out)["clips"]
            self.assertEqual(len(clips), 3)
            self.assertEqual(Path(clips[0]["path"]), (root/"frame.png").resolve())
            self.assertIn("00:00:00,100 --> 00:00:00,800", (out/"captions.srt").read_text())
            for i, plate in enumerate(clips[1:]):
                with Image.open(plate["path"]) as img:
                    self.assertEqual(img.getpixel((0,0))[3], 0)
                    pixels = [j%img.width for j, p in enumerate(img.getdata()) if p == (255,0,0,255)]
                    self.assertTrue(pixels)
                    self.assertEqual(sum(pixels)/len(pixels) < img.width/2, i == 0)
            with self.assertRaises(FileExistsError):
                build(project, words, out)
            with self.assertRaises(ValueError):
                build(result, words, root/"duplicate")
            self.assertFalse((root/"duplicate").exists())
            self.assertEqual(json.loads(project.read_text())["clips"], [clip])
