"""Use local media-library studies without adding footage to the timeline."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import reference_import as refs

URL = "https://www.youtube.com/watch?v=abcdefghijk"
STUDY_ID = "20261229-opening-0123456789ab"


class StudyImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        folder = self.root / "media library" / "reference-clips"
        folder.mkdir(parents=True)
        self.sidecar = folder / (STUDY_ID + ".info.json")
        self.mp4 = folder / (STUDY_ID + ".mp4")
        self.out = self.root / "new project" / "copy.json"
        self.record = dict(version=1, id=STUDY_ID, subject="opening", kind="reference",
                           category="study", tags=["pace"], title="Hook", creator="Demo", views=0,
                           note="Смена крупности", url=URL, rights="study", permission="",
                           file=None, sha256=None, bytes=None, duration=None, width=None, height=None)
        self.write()

    def write(self, **fields):
        self.record.update(fields)
        self.sidecar.write_text(json.dumps(self.record), encoding="utf-8")

    def with_video(self, content):
        self.mp4.write_bytes(content)
        self.write(file=self.mp4.name, sha256=hashlib.sha256(content).hexdigest(),
                   bytes=len(content), duration=0.4, width=96, height=96,
                   rights="authorized", permission="private authorization details")

    def cli(self, *args):
        with patch("socket.getaddrinfo", side_effect=AssertionError("unexpected network")), \
                redirect_stdout(io.StringIO()) as buff:
            refs.main([*map(str, args), "--out", str(self.out)])
        return json.loads(buff.getvalue())

    def reject(self, *args):
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as exc:
            self.cli(*args)
        self.assertEqual(exc.exception.code, 2)
        self.assertFalse(self.out.exists())
        return errors.getvalue()

    def test_link_only_and_note_override(self):
        result = self.cli("--study", self.sidecar)
        saved = json.loads(self.out.read_text())
        row, = saved["referenceLinks"]
        self.assertEqual(result["reference"], row)
        self.assertEqual(saved["version"], 2)
        self.assertEqual(saved["clips"], [])
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        self.assertTrue(row["studyOnly"])
        self.assertEqual(row["studyId"], STUDY_ID)
        self.assertNotIn("path", row)
        for field in ("note", "url", "title", "views", "tags", "creator"):
            self.assertEqual(row[field], self.record[field])
        first = self.out
        self.out = self.root / "again.json"
        self.reject("--project", first, "--study", self.sidecar)
        self.cli("--project", first, "--study", self.sidecar, "--replace", "--note", "New note")
        updated, = json.loads(self.out.read_text())["referenceLinks"]
        self.assertEqual(updated["note"], "New note")
        self.assertEqual(json.loads(first.read_text()), saved)
        self.assertEqual(json.loads(self.sidecar.read_text()), self.record)

    def test_verified_silent_relative_link_preserves_timeline(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=96x96:d=0.4",
                        "-an", "-c:v", "libx264", "-threads", "1", str(self.mp4)], check=True)
        self.with_video(self.mp4.read_bytes())
        clip = dict(id="one", track=1, kind="text", text="Demo", at=0, duration=1)
        src = self.root / "source.json"
        src.write_text(json.dumps(dict(version=2, fps=25, clips=[clip])))
        result = self.cli("--study", self.sidecar, "--project", src)
        saved = json.loads(self.out.read_text())
        self.assertEqual((saved["fps"], saved["clips"]), (25, [clip]))
        row, = saved["referenceLinks"]
        self.assertEqual(result["reference"], row)
        self.assertFalse(Path(row["path"]).is_absolute())
        self.assertEqual((self.out.parent / row["path"]).resolve(), self.mp4)
        self.assertNotIn("private authorization details", self.out.read_text())
        self.assertNotIn("permission", row)
        self.assertNotIn("rights", row)
        self.assertEqual(list(self.out.parent.iterdir()), [self.out])

    def test_reject_ambiguous_sources_before_any_transfer(self):
        self.reject()
        with patch("stream_import.fetch_source", side_effect=AssertionError("unexpected transfer")):
            for args in [(URL,), ("--local", self.mp4), ("--video-url", "https://files.example/demo.mp4"),
                         ("--video-url", "")]:
                with self.subTest(args=args):
                    self.reject("--study", self.sidecar, *args)

    def test_reject_non_reference_and_unsafe_records(self):
        self.with_video(b"placeholder")
        inbox = self.sidecar.parent.parent / "_inbox"
        inbox.mkdir()
        video = inbox / self.sidecar.name
        video.write_text(json.dumps(dict(self.record, kind="video", category="demo")))
        (inbox / self.mp4.name).write_bytes(self.mp4.read_bytes())
        self.assertIn("reference-clips", self.reject("--study", video))
        with patch("footage_video.inspect_video", side_effect=AssertionError("unsafe media path")):
            self.write(file="../_inbox/" + self.mp4.name)
            self.reject("--study", self.sidecar)
            self.write(file=self.mp4.name)
            self.mp4.write_bytes(b"tamper test")
            self.reject("--study", self.sidecar)
            self.mp4.unlink()
            self.reject("--study", self.sidecar)
            self.mp4.symlink_to(inbox / self.mp4.name)
            self.reject("--study", self.sidecar)

    def test_hash_alone_cannot_certify_a_silent_video(self):
        self.with_video(b"#EXTM3U\nhttps://files.example/other.mp4")
        self.reject("--study", self.sidecar)
        with patch("footage_video.inspect_video", side_effect=ValueError("Unexpected audio track")):
            self.assertIn("audio", self.reject("--study", self.sidecar))
        info = dict(width=96, height=96, duration=0.4, codec="h264")
        for field in [dict(codec="mpeg4"), dict(width=160), dict(duration=2)]:
            with self.subTest(field=field), patch("footage_video.inspect_video", return_value={**info, **field}):
                self.assertIn("recorded", self.reject("--study", self.sidecar))


if __name__ == "__main__":
    unittest.main()
