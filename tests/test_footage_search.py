"""Offline lookups and no-replace exports from a synthetic footage catalogue."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import footage_search
import media_library


class FootageSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "sample.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=96x160:d=1",
                            "-an", "-threads", "1", "-c:v", "libx264", sample], check=True)
            cls.video = sample.read_bytes()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.root = self.work / "assets"
        self.out = self.work / "next.mp4"

    def record(self, subject="river", day="20261201", **changes):
        digest = hashlib.sha256(self.video).hexdigest()
        key = f"{day}-{subject}-{digest[:12]}"
        row = dict(version=1, id=key, subject=subject, kind="video", category="broll",
                   title="Café", tags=["Свет", "Early"], note="Morning", creator="Fran",
                   views=None, url="", rights="authorized", permission="Web campaign",
                   file=key + ".mp4", bytes=len(self.video), sha256=digest, duration=1,
                   width=96, height=160)
        row.update(changes)
        folder = self.root / ("_inbox" if row["kind"] == "video" else "reference-clips")
        folder.mkdir(parents=True, exist_ok=True)
        sidecar = folder / (key + ".info.json")
        sidecar.write_text(json.dumps(row))
        (folder / (key + ".mp4")).write_bytes(self.video)
        return row, sidecar

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as output, \
                patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected network access")):
            media_library.main(["--library", str(self.root), *map(str, args)])
        return json.loads(output.getvalue())

    def rejects(self, *args):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            self.cli(*args)
        self.assertEqual(error.exception.code, 2)

    def test_find_filters_unicode_dates_and_study_boundary(self):
        self.assertEqual(self.cli("find"), [])
        self.assertFalse(self.root.exists())
        older, sidecar = self.record()
        newer, _ = self.record("street", "20261202", category="location", tags=["Early"])
        study, _ = self.record("study", kind="reference", category="study",
                               url="https://www.youtube.com/watch?v=abcdefghijk")
        self.assertEqual([r["id"] for r in self.cli("find")], [newer["id"], older["id"]])
        self.assertEqual(self.cli("find", "--limit", 1)[0]["id"], newer["id"])
        hit, = self.cli("find", "CAFE\u0301 свет MORNING fran", "--category", "BROLL",
                        "--tag", "СВЕТ", "--tag", "early")
        self.assertEqual(hit["metadata"], str(sidecar))
        self.assertEqual(self.cli("find", "--tag", "Ear"), [])
        self.assertEqual(self.cli("find", "morning missing"), [])
        self.assertEqual(self.cli("find", "--kind", "reference")[0]["id"], study["id"])
        self.rejects("reuse", study["id"], "--out", self.out)
        self.rejects("find", "--limit", 0)
        self.rejects("find", "--tag", " ")

    def test_find_labels_and_moments_together(self):
        scenes = [dict(start=0, end=.5, label="Gate opens"), dict(start=.5, end=1, label="Bus")]
        self.record(labels=["bright", "vertical", "gate", "bus"], moments=scenes)
        hit, = self.cli("find", "vertical GATE river")
        self.assertEqual(hit["matchedMoments"], scenes[:1])
        self.assertEqual(hit["moments"], scenes)
        self.assertEqual(self.cli("find", "gate bus"), [])

    def test_authorised_copy_is_independent_private_and_fresh(self):
        row, sidecar = self.record()
        source = sidecar.parent / row["file"]
        action = ["reuse", row["id"], "--out", self.out]
        result = self.cli(*action)
        self.assertEqual(result["permission"], row["permission"])
        self.assertEqual(result["metadata"], str(sidecar))
        self.assertEqual(self.out.read_bytes(), self.video)
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        self.out.write_bytes(b"edited")
        self.rejects(*action)
        self.assertEqual(self.out.read_bytes(), b"edited")
        self.assertEqual(source.read_bytes(), self.video)

    def test_reuse_rejects_tampering_links_and_unsafe_names(self):
        row, sidecar = self.record()
        source = sidecar.parent / row["file"]
        action = ["reuse", row["id"], "--out"]
        self.rejects(*action, self.out.with_suffix(".mov"))
        self.rejects("reuse", "../" + row["id"], "--out", self.out)
        source.write_bytes(b"broken")
        self.rejects(*action, self.out)
        source.write_bytes(bytes([self.video[0] ^ 1]) + self.video[1:])
        self.rejects(*action, self.out)
        source.write_bytes(self.video)
        original = source.rename(self.work / "original.mp4")
        source.symlink_to(original)
        self.rejects(*action, self.out)
        source.unlink()
        os.link(original, source)
        self.rejects(*action, self.out)
        source.unlink()
        original.rename(source)
        alias = self.work / "alias"
        alias.symlink_to(self.work)
        self.rejects(*action, alias / self.out.name)
        self.assertFalse(self.out.exists())
        self.out.symlink_to(self.work / "absent")
        self.rejects(*action, self.out)
        self.assertTrue(self.out.is_symlink())
        self.assertFalse(self.out.exists())

    def test_reuse_rechecks_media_and_handles_a_racing_writer(self):
        row, sidecar = self.record()
        action = ["reuse", row["id"], "--out", self.out]
        with patch.object(footage_search.footage_video, "inspect_video", side_effect=ValueError("audio")):
            self.rejects(*action)
        self.assertFalse(self.out.exists())

        def concurrent_write(path):
            self.out.write_bytes(b"other writer")
            return dict(width=row["width"], height=row["height"], duration=1, codec="h264")

        with patch.object(footage_search.footage_video, "inspect_video", side_effect=concurrent_write):
            self.rejects(*action)
        self.assertEqual(self.out.read_bytes(), b"other writer")
        self.assertEqual(set(self.work.iterdir()), {self.root, self.out})
        self.assertEqual((sidecar.parent / row["file"]).read_bytes(), self.video)

    def test_reuse_detects_permission_changes_before_publication(self):
        row, sidecar = self.record()

        def change_metadata(path):
            sidecar.write_text(json.dumps(dict(row, permission="Internal review only")))
            return dict(width=row["width"], height=row["height"], duration=1, codec="h264")

        with patch.object(footage_search.footage_video, "inspect_video", side_effect=change_metadata):
            self.rejects("reuse", row["id"], "--out", self.out)
        self.assertFalse(self.out.exists())
        self.assertEqual(set(self.work.iterdir()), {self.root})

    def test_reviewed_actions_preserve_original_metadata_and_restrict_changes(self):
        row, sidecar = self.record()
        original = sidecar.read_bytes()
        args = ["annotate", row["id"], "--category", "product", "--tag", "cup"]
        self.rejects(*args, "--moment", "0", "1.5", "Outside")
        self.rejects(*args, "--moment", "nan", "1", "Invalid")
        saved = self.cli(*args, "--moment", "0", ".5", "Lifts mug",
                         "--moment", ".5", "1", "Pours coffee")
        self.assertEqual(sidecar.read_bytes(), original)
        review = Path(saved["review"])
        self.assertFalse(review.stat().st_mode & 0o077)
        hit, = self.cli("find", "coffee", "--tag", "cup", "--category", "product")
        self.assertEqual(hit["matchedMoments"], [dict(start=.5, end=1, label="Pours coffee")])
        self.assertEqual(hit["permission"], row["permission"])
        self.rejects(*args, "--moment", "0", "1", "Overwrite")
        note = json.loads(review.read_bytes())
        for edit in (dict(sha256="0" * 64), dict(rights="owned"), dict(category="study")):
            review.write_text(json.dumps(dict(note, **edit)))
            self.rejects("find", "coffee")
        review.unlink()
        review.symlink_to(sidecar)
        self.rejects("find")

    def test_bad_sidecars_cannot_grant_access(self):
        row, sidecar = self.record()
        for change in (dict(permission=""), dict(rights="study"), dict(file="../../outside.mp4")):
            sidecar.write_text(json.dumps(dict(row, **change)))
            self.rejects("find")
            self.rejects("reuse", row["id"], "--out", self.out)
        sidecar.write_text(json.dumps(row))
        target = sidecar.rename(self.work / "external.json")
        sidecar.symlink_to(target)
        self.rejects("find")
        self.rejects("reuse", row["id"], "--out", self.out)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
