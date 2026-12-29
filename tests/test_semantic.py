"""Offline semantic-index tests. The encoders here use small deterministic fixtures."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import semantic


def vector(x, y):
    return [x, y] + [0]*510


class SemanticIndex(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root/"исходные кадры"
        self.folder.mkdir()
        scenes = []
        for i in [1, 2]:
            thumb = f"{i}.jpg"
            (self.folder/thumb).write_bytes(bytes([i]))
            scenes.append({"id": f"s{i:05d}", "path": "../source.mov", "thumbnail": thumb,
                           "start": i-1, "end": i, "labels": ["man"], "speech": "", "ocr": ""})
        self.src = self.folder/"index.json"
        self.src.write_text(json.dumps({"version": 1, "scenes": scenes}))
        self.data = semantic.read(self.folder)

    def test_action_and_description_search(self):
        untouched = self.src.read_bytes()
        annotations = {"s00002": "A man takes his shoes off."}
        embs = semantic.build(self.folder, self.data, annotations,
                              lambda p: vector(1, .05 if p.stem == "1" else 0),
                              lambda _s: vector(0, 1))
        hits = semantic.rank(self.data, embs, "someone is removing footwear", lambda _: vector(0, 1))
        self.assertEqual(hits[0]["id"], "s00002")  # note lifts a weaker frame
        self.assertEqual(hits[0]["evidence"]["wordOverlap"], 0)
        self.assertIn(annotations["s00002"], hits[0]["labels"])
        self.assertEqual(self.src.read_bytes(), untouched)

    def test_visual_ranking_and_browser_selection(self):
        (self.folder/"vectors.json").write_text(json.dumps({"s00001": [1,"a"], "s00002": [1,"b"]}))
        embs = semantic.build(self.folder, self.data, {},
                              lambda p: vector(5, 0) if p.stem == "1" else vector(0, .1), None)
        hits = semantic.rank(self.data, embs, "skiing", lambda _: vector(0, 4))
        self.assertEqual(hits[0]["score"], 1.0)
        out = self.root/"new selection"
        semantic.save(self.folder, dict(self.data, scenes=hits[:1]), embs, out)
        scene, = semantic.read(out)["scenes"]
        self.assertEqual((scene["id"], scene["start"], scene["end"]), ("s00002", 1, 2))
        self.assertEqual((out/scene["thumbnail"]).read_bytes(), bytes([2]))
        self.assertEqual(scene["path"], str(self.root/"source.mov"))
        self.assertEqual(list(json.loads((out/"vectors.json").read_text())), ["s00002"])
        self.assertEqual(list(json.loads((out/"clip.json").read_text())["vectors"]), ["s00002"])
        with self.assertRaises(ValueError):
            semantic.save(self.folder, self.data, embs, out)

    def test_preserve_speech_and_add_literal_note_matches(self):
        self.data["scenes"][1]["speech"] = "Готово"
        notes = {"s00001": "An apple is sliced."}
        embs = semantic.build(self.folder, self.data, notes, lambda _: vector(1, 0), lambda _: vector(0, 1))
        restored = self.root/"library"
        semantic.save(self.folder, self.data, embs, restored)
        read_back = semantic.read(restored)
        hits = semantic.rank(read_back, embs, "Готово", lambda _: vector(1, 0))
        self.assertEqual(hits[0]["id"], "s00002")
        self.assertEqual(hits[0]["evidence"]["wordOverlap"], 1.)
        hits = semantic.rank(read_back, embs, "sliced", lambda _: vector(1, 0))
        self.assertEqual(hits[0]["id"], "s00001")

    def test_invalid_notes_vectors_and_paths(self):
        with self.assertRaisesRegex(ValueError, "Unknown scene IDs"):
            semantic.build(self.folder, self.data, {"s00009":"test"}, None, None)
        (self.root/"private.jpg").write_bytes(b"private")
        self.data["scenes"][0]["thumbnail"] = "../private.jpg"
        with self.assertRaisesRegex(ValueError, "inside the scene index"):
            semantic.build(self.folder, self.data, {}, None, None)
        with self.assertRaises(ValueError):
            semantic.unit(semantic.pack([1, 2]))
        with self.assertRaises(ValueError):
            semantic.unit(vector(0, 0))

    def test_no_implicit_download_or_install_of_corrupt_data(self):
        with patch.object(semantic, "MODEL", self.root), patch("subprocess.run") as download:
            with self.assertRaisesRegex(ValueError, "missing or changed"):
                semantic.models()
            download.assert_not_called()
            with patch("sys.stderr"), self.assertRaisesRegex(ValueError, "checksum"):
                semantic.models(install=True)
            self.assertFalse((self.root/"tokenizer.json").exists())


if __name__ == "__main__":
    unittest.main()
