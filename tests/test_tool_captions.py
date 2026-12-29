"""Offline editor round-trips with real generated media and the local Studio session."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

from PIL import Image

SKILL = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL/"scripts"))
import karaoke
from studio import Project
from tool_captions import handle


class WordEditor(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mutable edit ")
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name).resolve()
        Image.new("RGB", (240, 320), "blue").save(root/"frame one.png")
        self.base = dict(version=2, width=240, height=320, fps=24, note="keep", clips=[
            dict(id="bg", kind="image", path="./frame one.png", at=0, duration=2, track=0),
            dict(id="native", kind="text", caption=True, text="Intro", at=0, duration=.25, track=1)])
        self.path = root/"edit.json"
        karaoke.save(self.path, self.base)
        self.session = Project(self.path, root)
        self.words = [dict(text="Look", start=.25, end=.5), dict(text="now", start=.75, end=1)]

    def apply(self, project, **options):
        request = dict(project=project, action="apply", style={"hold": False}, words=self.words, locked=[2])
        return handle(self.session, {**request, **options})["project"]

    def test_roundtrip(self):
        first = self.apply(self.base)
        self.assertEqual(first["clips"][:2], self.base["clips"])
        self.assertEqual(first["note"], "keep")
        self.assertEqual([c["track"] for c in first["clips"][2:]], [3]*3)
        self.assertEqual(self.session.project["clips"], self.base["clips"])
        with self.assertRaises(ValueError):
            self.apply(first)
        with self.assertRaises(ValueError):
            self.apply(first, replace=True, locked=[3])
        edits = [dict(text="Привет", start=.5, end=1.5)]
        second = self.apply(first, replace=True, words=edits, style={"uppercase":True})
        self.assertEqual(len(second["clips"]), 3)
        self.assertNotEqual(first["clips"][-1]["path"], second["clips"][-1]["path"])
        self.session.check(first)  # Previous plates are still usable by undo.
        self.session.save(second)
        reopened = Project(self.path, self.root)
        values = handle(reopened, dict(project=reopened.project, action="load"))
        self.assertEqual(values["words"], edits)
        self.assertTrue(values["style"]["uppercase"])
        self.assertEqual(values["limit"], 48)

    def test_load_legacy(self):
        out = self.root/"old"
        path = karaoke.build(self.path, self.words, out, replace=True)
        project = json.loads(path.read_text())
        del project["karaokeEdit"]
        path.write_text(json.dumps(project))
        session = Project(path, self.root)
        self.assertEqual(handle(session, dict(project=project, action="load"))["words"], self.words)
        (out/"words.json").unlink()
        (out/"words.json").symlink_to(self.path)
        self.assertTrue(handle(session, dict(project=project, action="load"))["warning"])

    def test_mixed_track_and_validation(self):
        with wave.open(str(self.root/"speech.wav"), "wb") as w:
            w.setparams((1, 2, 48000, 0, "NONE", ""))
            w.writeframes(b"\x00\x20"*48000)
        self.session.add("speech.wav")
        for track in (2, 3):
            self.base["clips"].append(dict(id=str(track), path="speech.wav", kind="audio", track=track,
                                           at=.5 if track == 2 else 0, duration=1))
        def recognition(audio, folder, language):
            self.assertEqual(language, "ru")
            with wave.open(str(audio)) as w:
                self.assertEqual(w.getnframes(), 72000)
                self.assertFalse(any(w.readframes(23000)))
                self.assertTrue(any(w.readframes(12000)))
            return [dict(text="Да", start=.25, end=.75)]
        req = dict(project=self.base, action="transcribe", track=2, language="ru")
        with patch("tool_captions.recognize", side_effect=recognition):
            self.assertEqual(handle(self.session, req)["words"][0]["start"], .5)
            self.base["trackSettings"] = {"2": {"mute": True}}
            with self.assertRaises(ValueError):
                handle(self.session, req)
        for bad in ([dict(self.words[0], end=.251)], [dict(self.words[0], end=3)],
                    [self.words[0], dict(self.words[1], start=.3)]):
            with self.assertRaises(ValueError):
                self.apply(self.base, words=bad)

    @unittest.skipUnless(shutil.which("node"), "requires Node for JS checks")
    def test_word_actions(self):
        code = (SKILL/"assets/editor/tools/captions.js").read_text()
        # Run the same pure edit operations without a browser or DOM.
        checks = """
        const assert = require("node:assert/strict");
        const words = [{start:0, end:1, text:"one two", speaker:1}];
        assert.equal(insert(words, 0, 24, 48, 0, 3), 1);
        assert.equal(words[0].end, .5);
        assert.deepEqual(words[1], {start:.5, end:1, text:"two", speaker:1});
        join(words, 0);
        assert.equal(words[0].text, "one two");
        assert.equal(insert(words, 0, 24, 48, 0), 1);
        assert.equal(check(words, 24, 48), 1);
        words[1].text = "three";
        assert.equal(check(words, 24, 48), -1);
        words[0].end = 1.1;
        assert.equal(check(words, 24, 48), 1);
        """
        script = code.split("  registerTool(")[0] + checks + "})();"
        subprocess.run(["node", "-e", script], check=True)
