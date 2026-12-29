"""Saved styles, normal captions, karaoke and transactional batch output."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import karaoke
from caption_presets import apply, get, store
from project import validate


class CaptionPresets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="caption library ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.library = self.root/"styles"
        self.src = self.root/"source.json"
        Image.new("RGB", (240,240), "blue").save(self.root/"blue.png")
        self.base = dict(id="image", kind="image", path="blue.png", track=0, at=0, duration=2)
        self.data = dict(version=2, width=240, height=240, clips=[self.base])
        karaoke.save(self.src, self.data)

    def test_library(self):
        values = get(self.library, "solo")
        values.update(color="#555555", group=2)
        path = store(self.library, "travel", values)
        self.assertEqual(get(self.library, "travel"), values)
        values["y"] = .66
        path.write_text(json.dumps(values))
        self.assertEqual(get(self.library, "travel")["y"], .66)
        with self.assertRaises(FileExistsError):
            store(self.library, "travel", values)
        for name in ("mint", "../other"):
            with self.assertRaises(ValueError):
                store(self.library, name, values)

    def test_batch_and_native_track(self):
        sub = dict(id="line", kind="text", caption=True, text="Sentence", y=.7,
                   at=0, duration=1, track=2, keyframes=[{"t":.5,"y":.72}])
        other = dict(sub, id="other", track=3)
        title = dict(sub, id="title", track=4, caption=False)
        project = self.root/"captions.json"
        karaoke.save(project, dict(self.data, clips=[self.base, sub, other, title]))
        outputs = apply([project,project], self.root/"restyled", get(self.library,"poster"), 2)
        self.assertEqual(len(outputs), 2)
        for out in outputs:
            clips = validate(json.loads(out.read_text()), out.parent)["clips"]
            self.assertEqual(clips[1]["text"], "SENTENCE")
            self.assertAlmostEqual(clips[1]["keyframes"][0]["y"], .61)
            self.assertEqual(clips[2]["text"], "Sentence")
            self.assertEqual(clips[3]["text"], "Sentence")
        bad = self.root/"failed"
        with self.assertRaises(ValueError):
            apply([project,self.src], bad, get(self.library,"ice"))
        self.assertFalse(bad.exists())

    def test_regenerate_overlays(self):
        words = [dict(start=0,end=.4,text="First"), dict(start=.4,end=.8,text="Next")]
        project = karaoke.build(self.src, words, self.root/"original")
        outputs = apply([project], self.root/"restyled", get(self.library,"solo"))
        out = outputs[0]
        clips = validate(json.loads(out.read_text()), out.parent)["clips"]
        self.assertEqual(len(clips), 3)
        self.assertEqual(Path(clips[1]["path"]).parent, out.parent/"plates")
        self.assertIn("Next", (out.parent/"captions.srt").read_text())
        self.assertEqual(json.loads((out.parent/"style.json").read_text())["group"], 1)
