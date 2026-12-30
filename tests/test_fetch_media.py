"""Exercise the intake and reuse CLIs offline with synthetic footage."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
POST = "https://youtu.be/abcd1234-W_?si=tracking"


class FetchMediaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.root = self.work / "Footage library"

    def video(self, audio=False):
        path = self.work / ("audio stream.mp4" if audio else "silent take.mp4")
        sound = ["-f", "lavfi", "-i", "anullsrc", "-c:a", "aac"] if audio else ["-an"]
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=96x160",
                        *sound, "-t", "1", "-threads", "1", "-c:v", "libx264", path], check=True)
        return path

    def cli(self, script, *args):
        command = [str(SCRIPTS / script), *map(str, args)]
        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]), patch.object(sys, "argv", command), \
                patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected network access")), \
                redirect_stdout(io.StringIO()) as output:
            runpy.run_path(command[0], run_name="__main__")
        return json.loads(output.getvalue())

    def fetch(self, kind, *args):
        return self.cli("fetch-media.py", kind, "--library", self.root, "--subject", "coast", *args)

    def library(self, *args):
        return self.cli("media_library.py", "--library", self.root, *args)

    def rejects(self, command, *args):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            command(*args)
        self.assertEqual(exc.exception.code, 2)

    def test_owned_take_survives_move_and_can_be_reused(self):
        source = self.video()
        original = source.read_bytes()
        saved = self.fetch("video", "--local", source, "--rights", "owned", "--confirm-silent",
                           "--creator", "Demo", "--title", "Dawn", "--category", "broll",
                           "--tag", "sea", "--tag", "morning")
        self.assertEqual(source.read_bytes(), original)
        key = saved["id"]
        self.assertRegex(key, r"^[0-9]{8}-coast-[0-9a-f]{12}$")
        self.assertEqual(Path(saved["metadata"]), self.root / "_inbox" / (key + ".info.json"))
        record = json.loads(Path(saved["metadata"]).read_bytes())
        self.assertEqual(record["file"], key + ".mp4")
        media = Path(saved["file"]).read_bytes()
        self.assertEqual(record["sha256"], hashlib.sha256(media).hexdigest())
        self.assertEqual(record["bytes"], len(media))
        self.assertEqual((record["width"], record["height"]), (96, 160))
        self.assertAlmostEqual(record["duration"], 1, delta=.05)
        self.assertCountEqual(record["tags"], ["morning", "sea"])

        self.root = self.root.rename(self.work / "Relocated library")
        row, = self.library("find", "dawn", "--category", "broll", "--tag", "sea")
        self.assertEqual(row["id"], key)
        self.assertEqual(self.library("find", "--category", "product"), [])
        out = self.work / "next film" / "opening.mp4"
        receipt = self.library("reuse", key, "--out", out)
        self.assertEqual(receipt["sha256"], record["sha256"])
        self.assertEqual(out.read_bytes(), media)

    def test_folder_indexes_good_clips_and_skips_renamed_duplicates(self):
        drop = self.work / "Originals"
        drop.mkdir()
        take = self.video().rename(drop / "Dawn.mp4")
        (drop / "broken.mp4").write_bytes(b"invalid")
        args = ["fetch-media.py", "video", "--library", self.root, "--folder", drop,
                "--creator", "Demo", "--rights", "owned", "--confirm-silent"]
        report = self.cli(*args)
        item, = report["added"]
        self.assertEqual(item["name"], take.name)
        rejected, = report["rejected"]
        self.assertEqual(rejected["name"], "broken.mp4")
        self.assertTrue(rejected["reason"])
        with Image.open(item["sheet"]) as sheet:
            self.assertEqual(sheet.format, "JPEG")
            sheet.verify()
        row = json.loads(Path(item["metadata"]).read_bytes())
        self.assertIn("vertical", row["labels"])
        self.assertTrue(row["moments"][0]["label"])
        renamed = take.rename(drop / "Another name.mp4")
        (self.root / "_inbox" / "legacy.info.json").write_text("unrelated")
        loop = drop / "circular.mp4"
        loop.symlink_to(loop.name)
        repeat = self.cli(*args)
        self.assertEqual({r["name"] for r in repeat["rejected"]}, {"broken.mp4", loop.name})
        self.assertEqual(repeat["added"], [])
        self.assertEqual(repeat["skipped"], [{"name": renamed.name, "id": item["id"]}])

    def test_link_only_study_stays_offline_and_out_of_reuse(self):
        saved = self.fetch("reference", "--post", POST, "--title", "Opening", "--views", "123",
                           "--duration", "3.5", "--note", "Смена плана")
        self.assertIsNone(saved["file"])
        self.assertEqual(Path(saved["metadata"]).parent, self.root / "reference-clips")
        row, = self.library("find", "--kind", "reference")
        self.assertEqual(row["url"], "https://www.youtube.com/watch?v=abcd1234-W_")
        self.assertEqual((row["rights"], row["category"]), ("study", "study"))
        self.assertEqual((row["views"], row["duration"], row["note"]), (123, 3.5, "Смена плана"))
        self.assertIsNone(row["sha256"])
        self.assertEqual(self.library("find"), [])
        self.assertFalse(list(self.root.rglob("*.mp4")))

    def test_permission_to_study_a_file_does_not_make_it_reusable(self):
        saved = self.fetch("reference", "--post", POST, "--local", self.video(),
                           "--creator", "Demo", "--rights", "authorized", "--confirm-silent",
                           "--permission", "Approved for review")
        self.assertTrue(Path(saved["file"]).is_file())
        row, = self.library("find", "--kind", "reference")
        self.assertEqual(row["permission"], "Approved for review")
        self.assertEqual(self.library("find"), [])
        out = self.work / "copy.mp4"
        self.rejects(self.library, "reuse", saved["id"], "--out", out)
        self.assertFalse(out.exists())

    def test_strip_confirmed_original_audio_only_from_owned_local_video(self):
        def codecs(path):
            return subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                            "stream=codec_name", "-of", "csv=p=0", path],
                                           text=True).splitlines()

        flags = ["--creator", "Demo", "--confirm-original-audio"]
        local = ["--local", self.video()]
        owned = ["--rights", "owned"]
        for args in (["video", *local, "--rights", "authorized", "--permission", "Approved"],
                     ["video", *owned, "--video-url", "https://files.example/take.mp4",
                      "--allow-host", "files.example"],
                     ["reference", *local, *owned, "--post", POST],
                     ["video", *local, *owned, "--confirm-silent"]):
            with self.subTest(args=args):
                self.rejects(self.fetch, *args, *flags)
        source = self.video(audio=True)
        saved = self.fetch("video", "--local", source, *owned, *flags)
        self.assertIn("aac", codecs(source))
        self.assertEqual(codecs(saved["file"]), ["h264"])
        self.assertEqual(json.loads(Path(saved["metadata"]).read_bytes())["sourceAudio"], "creator-original")
        silent = self.fetch("video", *local, *owned, *flags)
        self.assertEqual(json.loads(Path(silent["metadata"]).read_bytes())["sourceAudio"], "silent")

    def test_reject_incomplete_rights_wrong_category_and_embedded_audio(self):
        local = ["--local", self.video(), "--creator", "Demo"]
        owned = ["--rights", "owned", "--confirm-silent"]
        for args in (["video", *local, "--confirm-silent"],
                     ["video", *local, "--rights", "owned"],
                     ["video", *local, "--rights", "authorized", "--confirm-silent"],
                     ["video", *local, *owned, "--category", "study"],
                     ["reference", "--post", POST, "--category", "broll"],
                     ["video", "--local", self.video(audio=True), "--creator", "Demo", *owned]):
            with self.subTest(args=args):
                self.rejects(self.fetch, *args)
        self.assertFalse([p for p in self.root.rglob("*") if p.is_file()])


if __name__ == "__main__":
    unittest.main()
