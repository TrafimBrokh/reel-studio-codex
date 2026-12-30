"""Exercise the private soundtrack index with locally generated, non-musical PCM."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts/music_library.py"


class MusicLibrary(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="local audio ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "source"
        self.source.mkdir()
        self.manifest = self.source / "approve.json"
        self.library = self.root / "index" / "music-library.json"
        self.rows = [
            dict(path="short.wav", title="First", moods=["quiet"], tags=["snow"], energy=.1),
            dict(path="long.wav", title="Second", moods=["quiet"], tags=["snow"], energy=.9),
            dict(path="ночь 3.wav", title="Third", moods=["надежда", "bright"], tags=["маяк"], energy=.5),
        ]
        for i, row in enumerate(self.rows, 1):
            row["licensed"] = True
            with wave.open(str(self.source / row["path"]), "wb") as stream:
                stream.setparams((1, 2, 8000, 0, "NONE", ""))
                stream.writeframes(bytes([i, 0]) * (8000 * i))

    def invoke(self, *args, reject=False):
        result = subprocess.run([sys.executable, "-B", SCRIPT, *args], cwd=self.root,
                                capture_output=True, encoding="utf-8", timeout=20)
        if reject:
            self.assertNotEqual(result.returncode, 0, args)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def index(self):
        self.manifest.write_text(json.dumps(self.rows), encoding="utf-8")
        self.invoke("index", self.manifest, "-o", "index")
        return json.loads(self.library.read_bytes())

    def suggest(self, name, topic, *options):
        self.invoke("suggest", self.library, "--topic", topic, *options, "-o", name)
        return json.loads((self.root / name / "music-suggestions.json").read_bytes())

    def test_only_declared_files_are_indexed_relative_to_manifest(self):
        (self.source / "undeclared.wav").write_bytes((self.source / "long.wav").read_bytes())
        self.rows[0]["notes"] = "unrelated field"
        tracks = self.index()["tracks"]
        lengths = {str(self.source / item["path"]): i for i, item in enumerate(self.rows, 1)}
        self.assertCountEqual([row["path"] for row in tracks], lengths.keys())
        for row in tracks:
            path = Path(row["path"])
            self.assertIs(row["licensed"], True)
            self.assertNotIn("notes", row)
            self.assertEqual(row["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(row["duration"], lengths[row["path"]])

    def test_refuses_duplicate_paths_and_non_audio_files(self):
        (self.source / "invalid.wav").write_bytes(b"invalid audio")
        for path in ("./short.wav", "invalid.wav"):
            with self.subTest(path=path):
                rows = [self.rows[0], dict(self.rows[1], path=path)]
                self.manifest.write_text(json.dumps(rows), encoding="utf-8")
                self.invoke("index", self.manifest, "-o", "invalid", reject=True)
                self.assertFalse((self.root / "invalid").exists())

    def test_suggest_ranks_before_limiting_and_filters_short_recordings(self):
        self.index()
        matches = self.suggest("ru", "МАЯК!", "--limit", "1")
        self.assertEqual([row["path"] for row in matches["matches"]], [str(self.source / "ночь 3.wav")])
        self.assertEqual(matches["stale"], [])
        moods = self.suggest("moods", "other", "--mood", "bright", "--mood", "Надежда")
        self.assertEqual(moods["matches"][0]["title"], "Third")
        self.assertCountEqual(moods["matches"][0]["matched_moods"], ["bright", "надежда"])
        for energy, title in (("0.1", "First"), ("0.9", "Second")):
            rows = self.suggest(energy, "SNOW", "--mood", "Quiet", "--energy", energy)["matches"]
            self.assertEqual(rows[0]["title"], title)
            self.assertGreater(rows[0]["score"], rows[1]["score"])
        rows = self.suggest("full", "snow", "--duration", "2", "--energy", "0.1")["matches"]
        self.assertEqual(rows[0]["title"], "Second")
        self.assertNotIn("First", {row["title"] for row in rows})
        self.assertEqual(self.suggest("none", "snow", "--duration", "4")["matches"], [])

    def test_content_and_path_changes_exclude_stale_tracks(self):
        self.index()
        changed, missing, relinked = (self.source / row["path"] for row in self.rows)
        before = changed.stat()
        contents = changed.read_bytes()
        changed.write_bytes(contents[:-1] + b"\x01")
        os.utime(changed, ns=(before.st_atime_ns, before.st_mtime_ns))
        partial = self.suggest("partial", "snow")
        self.assertCountEqual([row["title"] for row in partial["matches"]], ["Second", "Third"])
        self.assertEqual([row["path"] for row in partial["stale"]], [str(changed)])
        missing.unlink()
        alternate = relinked.rename(self.source / "elsewhere.wav")
        relinked.symlink_to(alternate)
        result = self.suggest("drift", "snow")
        self.assertEqual(result["matches"], [])
        self.assertCountEqual([row["path"] for row in result["stale"]],
                              [str(changed), str(missing), str(relinked)])
        self.assertTrue(all(row["reason"] for row in result["stale"]))

    def test_requires_explicit_approval_even_for_one_bad_item(self):
        for changes in ({"licensed": False}, {"licensed": 1}, {"energy": True}, {"energy": 1.1}):
            with self.subTest(changes=changes):
                rows = [self.rows[0], dict(self.rows[1], **changes)]
                self.manifest.write_text(json.dumps(rows), encoding="utf-8")
                self.invoke("index", self.manifest, "-o", "invalid", reject=True)
                self.assertFalse((self.root / "invalid").exists())
        data = self.index()
        del data["tracks"][0]["licensed"]
        self.library.write_text(json.dumps(data), encoding="utf-8")
        self.invoke("suggest", self.library, "--topic", "snow", "-o", "invalid", reject=True)
        self.assertFalse((self.root / "invalid").exists())

    def test_rejects_bad_query_parameters(self):
        self.index()
        for flag, value in (("--energy", "nan"), ("--duration", "inf"), ("--limit", "0")):
            with self.subTest(flag=flag):
                self.invoke("suggest", self.library, "--topic", "snow", flag, value, "-o", "bad", reject=True)
                self.assertFalse((self.root / "bad").exists())

    def test_private_fresh_outputs_for_both_commands(self):
        self.index()
        self.suggest("picks", "snow")
        suggestions = self.root / "picks/music-suggestions.json"
        for path, args in ((self.library, ("index", self.manifest)),
                           (suggestions, ("suggest", self.library, "--topic", "маяк"))):
            self.assertEqual(path.parent.stat().st_mode & 0o077, 0)
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            before = path.read_bytes()
            self.invoke(*args, "-o", path.parent, reject=True)
            self.assertEqual(path.read_bytes(), before)
            link = self.root / (args[0] + "-link")
            target = self.root / "unexpected"
            link.symlink_to(target, target_is_directory=True)
            self.invoke(*args, "-o", link, reject=True)
            self.assertTrue(link.is_symlink())
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
