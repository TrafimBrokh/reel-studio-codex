"""Verify footage normalization offline using two-frame FFmpeg fixtures."""
import json
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from footage_video import prepare_video


LIMIT = 2 * 1024 * 1024


class FootageVideo(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "ready clip.mp4"

    def make_clip(self, *options, size="96x64"):
        source = self.root / "source.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        f"color=blue:s={size}:r=5:d=0.4", *options, "-threads", "1", str(source)],
                       check=True)
        return source

    def check_output(self, source, expected):
        info = prepare_video(source, self.output, LIMIT)
        probe = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(self.output)
        ]))
        self.assertIn("mp4", probe["format"]["format_name"].split(","))
        video, = probe["streams"]
        self.assertEqual((video["codec_type"], video["codec_name"]), ("video", "h264"))
        self.assertEqual(video["pix_fmt"], "yuv420p")
        self.assertEqual(video["sample_aspect_ratio"], "1:1")
        self.assertEqual((video["width"], video["height"]), expected)
        self.assertEqual((info["width"], info["height"]), expected)
        self.assertAlmostEqual(float(video["duration"]), 0.4, delta=0.05)
        self.assertAlmostEqual(info["duration"], float(video["duration"]), delta=0.01)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)
        return probe

    def test_transcode_without_upscaling_or_changing_source(self):
        source = self.make_clip("-c:v", "mpeg4", "-metadata", "title=private-fixture-title")
        original = source.read_bytes()
        self.assertIn(b"private-fixture-title", original)
        output = self.check_output(source, (96, 64))
        self.assertNotIn("private-fixture-title", json.dumps(output))
        self.assertEqual(source.read_bytes(), original)

    def test_long_edge_limit_on_wide_footage(self):
        self.check_output(self.make_clip("-c:v", "libx264", size="2160x540"), (1920, 480))

    def test_short_edge_limit_on_portrait_footage(self):
        self.check_output(self.make_clip("-c:v", "libx264", size="1152x1536"), (1080, 1440))

    def test_preserve_display_ratio_with_non_square_pixels(self):
        self.check_output(self.make_clip("-vf", "setsar=2", "-c:v", "libx264"), (96, 32))

    def test_phone_rotation_is_applied_to_the_pixels(self):
        source = self.make_clip("-c:v", "libx264")
        portrait = self.root / "phone.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-display_rotation", "90", "-i", str(source),
                        "-c", "copy", str(portrait)], check=True)
        self.check_output(portrait, (64, 96))

    def test_reject_even_silent_audio(self):
        source = self.make_clip("-f", "lavfi", "-i", "anullsrc=d=0.4", "-map", "0:v", "-map", "1:a",
                                "-c:v", "libx264", "-c:a", "aac")
        with self.assertRaisesRegex(ValueError, "audio"):
            prepare_video(source, self.output, LIMIT)
        self.assertFalse(self.output.exists())

    def test_reject_cover_art_even_with_real_video(self):
        source = self.make_clip("-f", "lavfi", "-i", "color=green:s=16x16:r=5:d=0.2",
                                "-map", "0:v", "-map", "1:v", "-c:v:0", "libx264", "-c:v:1", "png",
                                "-disposition:v:1", "attached_pic")
        with self.assertRaisesRegex(ValueError, "attached"):
            prepare_video(source, self.output, LIMIT)
        self.assertFalse(self.output.exists())

    def test_reject_ambiguous_video_tracks(self):
        source = self.make_clip("-map", "0:v", "-map", "0:v", "-c:v", "libx264")
        with self.assertRaises(ValueError):
            prepare_video(source, self.output, LIMIT)
        self.assertFalse(self.output.exists())

    def test_reject_disguised_playlist_and_truncated_mp4(self):
        source = self.make_clip("-c:v", "libx264")
        disguised = self.root / "playlist.mp4"
        disguised.write_text(f"ffconcat version 1.0\nfile {source.name}\n")
        truncated = self.root / "partial.mp4"
        truncated.write_bytes(source.read_bytes()[:64])
        for path in (disguised, truncated):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    prepare_video(path, self.output, LIMIT)
                self.assertFalse(self.output.exists())

    def test_input_size_limit_leaves_no_partial_files(self):
        source = self.make_clip("-c:v", "libx264")
        with self.assertRaises(ValueError):
            prepare_video(source, self.output, source.stat().st_size - 1)
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_output_must_also_fit_byte_limit(self):
        # This small MPEG-4 clip fits the budget, but H.264 encoding adds overhead.
        source = self.make_clip("-c:v", "mpeg4")
        with self.assertRaisesRegex(ValueError, "Normalized"):
            prepare_video(source, self.output, source.stat().st_size)
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_refuse_source_symlink_and_dangling_output_symlink(self):
        source = self.make_clip("-c:v", "libx264")
        alias = self.root / "alias.mp4"
        alias.symlink_to(source)
        with self.assertRaises(ValueError):
            prepare_video(alias, self.output, LIMIT)
        self.assertFalse(self.output.exists())
        target = self.root / "missing.mp4"
        self.output.symlink_to(target)
        with self.assertRaises(ValueError):
            prepare_video(source, self.output, LIMIT)
        self.assertTrue(self.output.is_symlink())
        self.assertFalse(target.exists())

    def test_existing_destination_survives(self):
        source = self.make_clip("-c:v", "libx264")
        self.output.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            prepare_video(source, self.output, LIMIT)
        self.assertEqual(self.output.read_bytes(), b"keep")
