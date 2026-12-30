"""Verify independent producer handoffs, including concurrency and untrusted material."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import creator_library as lib


class CreatorLibrary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "private notes"
        self.common = ["--library", str(self.db), "--channel", "Север"]

    def test_from_one_film_to_another(self):
        file = self.root / "notes.md"
        file.write_text("На рассвете покажи весло. <do not execute>", encoding="utf-8")
        args = ["add", *self.common, "--file", str(file), "--title", "Озеро",
                "--episode", "one", "--tag", "водА", "--kind", "research"]
        saved = lib.cli(args)
        self.assertTrue(saved["added"])
        self.assertFalse(lib.cli(args)["added"])
        file.unlink()
        for term in ("ВЕСЛО", "озеро", "вода"):
            hit, = lib.cli(["search", term, *self.common])
            self.assertEqual(hit["id"], saved["id"])
            self.assertEqual(hit["origin"], file.name)
            self.assertEqual(hit["episode"], "one")
        self.assertIn("<do not execute>", lib.cli(["get", saved["id"], *self.common])["text"])
        self.assertFalse(lib.search(self.db, "юг", "озеро"))
        self.assertFalse(lib.search(self.db, "Север", "озеро", kind="hook"))
        with self.assertRaises(ValueError):
            lib.entry(self.db, "юг", saved["id"])
        self.assertEqual(lib.cli(["forget", saved["id"], *self.common])["removed"], saved["id"])
        self.assertFalse(lib.search(self.db, "Север"))

    def test_parallel_saves(self):
        items = [lib.card("review", "Lake", "Clear opening")]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: lib.save(self.db, "garden", items)[0], range(12)))
        self.assertEqual(sum(r["added"] for r in results), 1)
        self.assertEqual(len(lib.search(self.db, "garden")), 1)
        self.assertFalse(next(self.db.glob("*.sqlite3")).stat().st_mode & 0o077)

    def test_bad_batch_link_and_modified_content(self):
        item = lib.card("idea", "Something", "A test")
        with self.assertRaises(ValueError):
            lib.save(self.db, "garden", [item, dict(item, text="")])
        self.assertFalse(self.db.exists())
        alias = self.root / "link"
        alias.symlink_to(self.db)
        with self.assertRaises(ValueError):
            lib.save(alias, "garden", [item])
        lib.save(self.db, "garden", [item])
        db = sqlite3.connect(next(self.db.glob("*.sqlite3")))
        db.execute("UPDATE notes SET kind='hook'")
        db.commit()
        db.close()
        with self.assertRaises(ValueError):
            lib.search(self.db, "garden")

    def test_yo_in_long_russian_excerpt(self):
        lib.save(self.db, "North", [lib.card("idea", "Texture", "x " * 480 + "шёлк", episode="кадр")])
        self.assertIn("шёлк", lib.search(self.db, "North", "шелк", episode=" кадр ")[0]["excerpt"])

    def test_casefold_cannot_break_subsequent_lookups(self):
        with self.assertRaises(ValueError):
            lib.card("idea", "Text", "Body", tags=["İ"*48])
        lib.save(self.db, "North", [lib.card("idea", "Text", "Body", tags=["İ"])])
        self.assertEqual(len(lib.search(self.db, "North")), 1)

    def test_relevance_beats_recency(self):
        lib.save(self.db, "x", [lib.card("hook", "Boat", "Morning"),
                                lib.card("hook", "Light", "Boat in the distance")])
        self.assertEqual(lib.search(self.db, "x", "boat", limit=1)[0]["title"], "Boat")
        self.assertFalse(lib.search(self.db, "x", "cat"))
