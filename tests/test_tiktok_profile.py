"""Offline TikTok previews with account subprocess isolation and no renderer."""
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
from media_ranges import bounds, copy_bytes


class TikTokProfile(unittest.TestCase):
    def test_import_without_site_packages(self):
        subprocess.run([sys.executable, "-B", "-S", "-c",
                        "import sys, tiktok_publish; assert 'studio' not in sys.modules"],
                       cwd=SCRIPTS, check=True)

    def test_preview_bytes(self):
        for header, expected in [(None, b"012345"), ("bytes=1-3", b"123"),
                                 ("bytes=4-", b"45"), ("bytes=-3", b"345"),
                                 ("bytes=2-8", b"2345"), ("bytes=-8", b"012345")]:
            with self.subTest(header=header):
                start, stop = bounds(header, 6)
                source, output = BytesIO(b"012345"), BytesIO()
                source.seek(start)
                copy_bytes(source, output, stop - start)
                self.assertEqual(output.getvalue(), expected)
        for header in ("bytes=6-", "bytes=-0", "bytes=-", "bytes=3-2", "bytes=1-2,4-5"):
            with self.subTest(header=header), self.assertRaises(ValueError):
                bounds(header, 6)
        with self.assertRaises(ValueError):
            copy_bytes(BytesIO(b"x"), BytesIO(), 2)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_account_dry_run(self):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "blank clip.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "color=gray:s=96x64:r=25:d=1", "-c:v", "libx264", str(video)], check=True)
            # Use a fresh profile registry, without inheriting account data.
            env = dict(PATH=os.environ["PATH"], HOME=folder, REEL_TIKTOK_TOKEN_EXAMPLE="fixture")

            def accounts(*args):
                return json.loads(subprocess.check_output(
                    [sys.executable, "-B", str(SCRIPTS / "accounts.py"), *args], env=env))

            accounts("save", "tiktok", "EXAMPLE", "--allow", "publish")
            result = accounts("run", "tiktok", "EXAMPLE", "publish", str(video))
            self.assertIs(result["dry_run"], True)
            self.assertEqual(result["file"], video.name)
            self.assertEqual(result["bytes"], video.stat().st_size)
            self.assertEqual((result["width"], result["height"]), (96, 64))
