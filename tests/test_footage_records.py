"""Offline tests for footage metadata, study-only records and file integrity."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import footage_records as records


POST = "https://www.youtube.com/watch?v=abcdefghijk"
DATA = b"synthetic footage"
SHA = hashlib.sha256(DATA).hexdigest()
ID = "20261229-sunrise-" + SHA[:12]


def video():
    return dict(version=1, id=ID, subject="sunrise", kind="video", category="broll",
                tags=["morning"], title="Рассвет", creator="Demo", views=0, note="", url="",
                rights="owned", permission="", file=ID + ".mp4", sha256=SHA, bytes=len(DATA),
                duration=2.5, width=200, height=120)


def study_link():
    return dict(video(), kind="reference", category="study", url=POST, creator="", rights="study",
                file=None, sha256=None, bytes=None, duration=None, width=None, height=None)


class FootageMetadata(unittest.TestCase):
    def test_allowed_records(self):
        study = dict(video(), kind="reference", category="study", url=POST)
        licensed = dict(video(), rights="authorized", permission="Creator release 42")
        for row in (video(), licensed, study, study_link(), dict(study_link(), duration=1.5)):
            self.assertEqual(records.validate(row), row)

    def test_normalization_keeps_original_metadata_intact(self):
        row = dict(video(), tags=[" Morning   LIGHT "], category="BROLL", note="  Sky  ")
        normalized = records.validate(row)
        self.assertEqual(normalized, dict(video(), tags=["morning light"], note="Sky"))
        self.assertEqual(row["tags"], [" Morning   LIGHT "])
        self.assertEqual(row["note"], "  Sky  ")

    def test_fields_and_types(self):
        row = video()
        for key in row:
            missing = row.copy()
            del missing[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                records.validate(missing)
        for change in (dict(version=True), dict(extra=True), dict(kind="audio"), dict(kind=[]),
                       dict(category="bad"), dict(rights={}), dict(category=None),
                       dict(subject="other"), dict(tags="tag"), dict(tags=[7]), dict(tags=[""]),
                       dict(tags=["Morning", "morning"]), dict(tags=["x" * 51]),
                       dict(tags=list(map(str, range(21)))), dict(note="one\ntwo"),
                       dict(title="x" * 201), dict(creator="x" * 121), dict(views=-1),
                       dict(views=False), dict(bytes=True), dict(width=0), dict(height=1.5),
                       dict(duration=0), dict(duration=float("nan")), dict(duration=float("inf")),
                       dict(sha256=SHA.upper()), dict(sha256=SHA[:-1])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                records.validate(dict(row, **change))

    def test_files_require_rights_and_creator(self):
        for change in (dict(creator=""), dict(rights="study"), dict(rights="authorized"),
                       dict(rights="authorized", permission="   "), dict(file=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                records.validate(dict(video(), **change))

    def test_annotations_have_finite_in_bounds_times(self):
        clip = dict(start=0, end=2.5, label="Sky")
        indexed = dict(video(), sourceHash=SHA, labels=["dawn"], moments=[clip])
        self.assertEqual(records.validate(indexed), indexed)
        for change in (dict(start=-1), dict(start=True), dict(end=0), dict(end=2.6),
                       dict(end=float("nan")), dict(label="")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                records.validate(dict(indexed, moments=[dict(clip, **change)]))
        for change in (dict(sourceHash="bad"), dict(labels=[""]), dict(labels=["x" * 101])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                records.validate(dict(indexed, **change))

    def test_link_cannot_claim_media_or_reuse_rights(self):
        for change in (dict(kind="video", category="broll"), dict(category="broll"),
                       dict(rights="owned", creator="Demo"), dict(file=ID + ".mp4"),
                       dict(sha256=SHA), dict(sourceHash=SHA), dict(permission="release"),
                       dict(bytes=len(DATA)), dict(width=200), dict(height=120),
                       dict(url=""), dict(url=POST + "&tracking=1"), dict(url="file:///example.mp4")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                records.validate(dict(study_link(), **change))

    def test_filename_must_be_bound_to_a_safe_id(self):
        for name in ("../" + ID, "/absolute/" + ID, "..\\" + ID, ID + "\n"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                records.validate(dict(video(), id=name, file=name + ".mp4"))
        for name in ("../" + ID + ".mp4", ID + ".mov", "other.mp4"):
            with self.subTest(file=name), self.assertRaises(ValueError):
                records.validate(dict(video(), file=name))


class FootageFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/"library"
        self.folder = self.root/"_inbox"
        self.sidecar = self.folder/(ID + ".info.json")
        self.media = self.folder/(ID + ".mp4")

    def populate(self):
        self.folder.mkdir(parents=True)
        self.sidecar.write_text(json.dumps(video()), encoding="utf-8")
        self.media.write_bytes(DATA)

    def test_directory_creation_and_scope(self):
        self.assertEqual(records.directory(self.root, "video"), self.folder)
        self.assertFalse(self.root.exists())
        refs = records.directory(self.root, "reference", create=True)
        self.assertEqual(refs, self.root/"reference-clips")
        for path in (self.root, refs):
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        with self.assertRaises(ValueError):
            records.directory(self.root, "../escape", create=True)
        with self.assertRaises(ValueError):
            records.directory(self.root/".."/"escape", "video", create=True)
        self.assertFalse((self.root.parent/"escape").exists())

    def test_sidecar_name_and_folder_bind_the_record(self):
        self.populate()
        renamed = self.sidecar.with_name("20261228-sunrise-" + SHA[:12] + ".info.json")
        self.sidecar.rename(renamed)
        with self.assertRaises(ValueError):
            records.load_record(renamed)
        # A reference with valid permissions and a local file still belongs only in studies.
        study = dict(video(), kind="reference", category="study", url=POST)
        self.sidecar.write_text(json.dumps(study), encoding="utf-8")
        with self.assertRaises(ValueError):
            records.load_record(self.sidecar)
        refs = records.directory(self.root, "reference", create=True)
        correct = refs/self.sidecar.name
        self.sidecar.rename(correct)
        self.assertEqual(records.load_record(correct), study)
        correct.write_text(json.dumps(video()), encoding="utf-8")
        with self.assertRaises(ValueError):
            records.load_record(correct)

    def test_content_and_size_checked_independently(self):
        self.populate()
        row = records.load_record(self.sidecar)
        self.assertEqual(row, video())
        self.assertEqual(records.fingerprint(self.media), (SHA, len(DATA)))
        self.assertEqual(records.verified_file(self.sidecar, row), self.media)
        self.media.write_bytes(DATA[::-1])
        with self.assertRaises(ValueError):
            records.verified_file(self.sidecar, row)
        self.media.write_bytes(DATA)
        bad_size = dict(row, bytes=len(DATA) + 1)
        self.sidecar.write_text(json.dumps(bad_size), encoding="utf-8")
        with self.assertRaises(ValueError):
            records.verified_file(self.sidecar, bad_size)

    def test_stale_rights_cannot_be_substituted(self):
        self.populate()
        current = dict(video(), rights="authorized", permission="Only use on channel A")
        self.sidecar.write_text(json.dumps(current), encoding="utf-8")
        self.assertEqual(records.verified_file(self.sidecar, current), self.media)
        with self.assertRaises(ValueError):
            records.verified_file(self.sidecar, video())

    def test_corrupt_or_ambiguous_sidecar(self):
        self.populate()
        duplicate = '{"rights":"study",' + json.dumps(video())[1:]
        for raw in ("{", "[]", duplicate):
            self.sidecar.write_text(raw, encoding="utf-8")
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                records.load_record(self.sidecar)
        self.sidecar.write_text(json.dumps(video()) + " " * (1024 * 1024), encoding="utf-8")
        with self.assertRaises(ValueError):
            records.load_record(self.sidecar)

    def test_hardlinked_files_are_rejected(self):
        self.populate()
        os.link(self.media, self.root/"second.mp4")
        with self.assertRaises(ValueError):
            records.verified_file(self.sidecar, video())
        (self.root/"second.mp4").unlink()
        os.link(self.sidecar, self.root/"second.json")
        with self.assertRaises(ValueError):
            records.load_record(self.sidecar)

    def test_links_to_identical_content_are_rejected(self):
        self.populate()
        for path in (self.media, self.sidecar, self.folder, self.root):
            with self.subTest(path=path.name):
                target = path.with_name("moved-" + path.name)
                path.rename(target)
                path.symlink_to(target, target_is_directory=target.is_dir())
                try:
                    with self.assertRaises(ValueError):
                        if path == self.media:
                            records.verified_file(self.sidecar, video())
                        else:
                            records.load_record(self.sidecar)
                finally:
                    path.unlink()
                    target.rename(path)


if __name__ == "__main__":
    unittest.main()
