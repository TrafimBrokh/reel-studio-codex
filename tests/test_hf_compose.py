"""Exercise the layered animation CLI with local fixtures and no npm runtime."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import hyperframes as hf


class Compose(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.out = self.root / "new cut"
        self.source = self.root / "source kit" / "beat.json"
        self.source.parent.mkdir()
        self.beat = dict(line="One more cup", why="Reveal the next step", width=720,
                         duration=2, fps=30, background="#000000", layers=[
                             dict(kind="bar", color="#00FF00", box=[270, 480, 540, 960],
                                  cue=.5, motion="cut")
                         ])
        for target in ("hyperframes.node_bin", "socket.create_connection"):
            guard = patch(target, side_effect=AssertionError(target))
            guard.start()
            self.addCleanup(guard.stop)

    def cli(self, *options, spec=None, out=None, fails=False):
        if spec is None:
            spec = self.source
            spec.write_text(json.dumps(self.beat), encoding="utf-8")
        out = out or self.out
        argv = ["hyperframes.py", "compose", "--spec", str(spec), "--out", str(out), *map(str, options)]
        stdout, stderr = StringIO(), StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
            if fails:
                with self.assertRaises(SystemExit) as exc:
                    hf.main()
                self.assertEqual(exc.exception.code, 2, stderr.getvalue())
                self.assertIn("error:", stderr.getvalue())
                return stderr.getvalue()
            hf.main()
        self.assertEqual(Path(stdout.getvalue().strip()).resolve(), out.resolve())
        return json.loads((out / "animation.json").read_bytes())

    def test_preview_resolves_word_cues_and_can_be_reused_without_source_files(self):
        image = self.source.parent / "logo copy.png"
        Image.new("RGBA", (80, 60), (70, 40, 100, 160)).save(image)
        words = self.source.parent / "words.json"
        words.write_text(json.dumps({"words": [
            {"word": "more", "start": .5, "end": .8},
            {"word": "One", "start": 4, "end": 4.2},
            {"word": "more", "start": 4.21, "end": 4.6},
            {"word": "cup", "start": 4.8, "end": 5.2},
        ]}))
        self.beat["layers"].extend([
            dict(kind="image", file=image.name, credit="Studio sample", motion="rise",
                 box=[90, 300, 900, 600], cue=0),
            dict(kind="text", text="Кофе <script> & milk", motion="fade",
                 box=[90, 1000, 900, 160], anchor="more"),
        ])
        with patch("subprocess.Popen", side_effect=AssertionError("HTML preview started a process")):
            spec = self.cli("--html-only", "--at", 4, "--words", words)
            self.assertEqual({p.name for p in self.out.iterdir()},
                             {"index.html", "animation.json", "animation.md", "assets"})
            for path in (self.out, *self.out.rglob("*")):
                self.assertEqual(path.stat().st_mode & 0o077, 0, path)
            self.assertEqual([layer["cue"] for layer in spec["layers"]], [.5, 0, .2])
            self.assertNotIn("anchor", spec["layers"][2])
            asset = Path(spec["layers"][1]["file"])
            self.assertEqual(asset.parent, Path("assets"))
            page = (self.out / "index.html").read_text(encoding="utf-8")
            self.assertIn("Кофе &lt;script&gt; &amp; milk", page)
            self.assertIn(f'src="{asset.as_posix()}"', page)
            self.assertRegex(page, r"animation-delay:\s*0\.20*s")
            self.assertNotRegex(page.lower(), r"<script|@import|https?://|file:|javascript:")
            notes = (self.out / "animation.md").read_text(encoding="utf-8")
            for phrase in (self.beat["line"], self.beat["why"], "Studio sample",
                           sha256(image.read_bytes()).hexdigest(), "4.2000s", "frame 6"):
                self.assertIn(phrase, notes)
            self.source.parent.rename(self.root / "archived")
            copy = self.root / "revision"
            replay = self.cli("--html-only", spec=self.out / "animation.json", out=copy)
        self.assertEqual(replay, spec)
        with Image.open(copy / replay["layers"][1]["file"]) as logo:
            self.assertEqual(logo.convert("RGBA").getpixel((0, 0)), (70, 40, 100, 160))

    def test_bad_spec_cannot_start_a_renderer(self):
        valid = json.dumps(self.beat)
        examples = ("{", "null", valid + " " * 65536, '{"width": 1080,' + valid[1:],
                    json.dumps(dict(self.beat, layers=[])),
                    json.dumps(dict(self.beat, script="external.js")),
                    json.dumps(dict(self.beat, width=True)), json.dumps(dict(self.beat, duration=0)))
        with patch.object(hf, "render") as render:
            for content in examples:
                with self.subTest(content=content):
                    self.source.write_text(content)
                    self.cli(spec=self.source, fails=True)
                    self.assertFalse(self.out.exists())
            render.assert_not_called()

    def test_offline_insert_respects_project_rate_caption_track_and_cut_frame(self):
        project = self.root / "edit.json"
        edit = dict(version=2, fps=25, clips=[
            dict(kind="text", id="picture", text="Intro", track=0, at=0, duration=4),
            dict(kind="text", id="caption", caption=True, text="Here", track=3, at=1, duration=2)
        ], trackSettings={"1": {"hidden": True}})
        project.write_text(json.dumps(edit))
        self.beat["duration"] = 1.15
        self.beat["layers"][0]["cue"] = .48
        spec = self.cli("--offline", "--project", project, "--at", 1.11)
        self.assertEqual((spec["fps"], spec["duration"]), (25, 29/25))
        self.assertEqual(json.loads(project.read_bytes()), edit)
        result = json.loads((self.out / "project.json").read_bytes())
        clip = result["clips"][-1]
        self.assertEqual((clip["path"], clip["track"], clip["at"], clip["volume"]),
                         ("insert.mp4", 2, 1.12, 0))
        hf.validate(result, self.out)
        movie = self.out / clip["path"]
        hf.verify(movie, spec)
        # Decode only the centre pixel from each frame. The cut starts on frame 12.
        pixels = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(movie), "-vf", "crop=8:8,scale=1:1",
            "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"
        ], timeout=30)
        self.assertEqual(len(pixels), 29 * 3)
        self.assertLess(max(pixels[:12 * 3]), 10)
        self.assertGreater(min(pixels[12 * 3 + 1::3]), 240)

    def test_untrusted_paths_and_invalid_layer_fields_leave_no_output(self):
        outside = self.root / "outside.png"
        Image.new("RGB", (64, 64)).save(outside)
        (self.source.parent / "linked.png").symlink_to(outside)
        box = [10, 10, 100, 100]
        layers = [dict(kind="image", file=name, box=box, cue=0) for name in
                  ("../outside.png", str(outside), "linked.png", "https://example.invalid/image.png")]
        layers.extend([
            dict(kind="bar", box=box, cue=0, html="<b>"),
            dict(kind="bar", box=[1000, 0, 81, 60], cue=0),
            dict(kind="bar", box=box, cue=0, color="red;display:none"),
            dict(kind="text", box=box, text="Late", cue=1.6),
            dict(kind="text", box=box, text="Missing", anchor="more"),
        ])
        for layer in layers:
            with self.subTest(layer=layer):
                self.beat["layers"] = [layer]
                self.cli("--html-only", fails=True)
                self.assertFalse(self.out.exists())

    def test_invalid_options_and_renderer_failure_do_not_publish_partial_results(self):
        project = self.root / "edit.json"
        project.write_text(json.dumps(dict(version=2, clips=[
            dict(kind="text", id="intro", text="Intro", track=0, at=0, duration=4)
        ])))
        with patch.object(hf, "render", side_effect=ValueError("test renderer failed")) as render:
            for args in (("--offline", "--html-only"), ("--project", project),
                         ("--project", project, "--at", 0, "--html-only")):
                with self.subTest(args=args):
                    self.cli(*args, fails=True)
                    self.assertFalse(self.out.exists())
            render.assert_not_called()
            self.assertIn("test renderer failed", self.cli(fails=True))
            render.assert_called_once()
            self.assertFalse(self.out.exists())
        self.out.mkdir()
        marker = self.out / "keep.txt"
        marker.write_text("unchanged")
        self.cli("--html-only", fails=True)
        self.assertEqual(list(self.out.iterdir()), [marker])
        self.assertEqual(marker.read_text(), "unchanged")
        link = self.root / "broken link"
        link.symlink_to(self.root / "missing")
        self.cli("--html-only", out=link, fails=True)
        self.assertTrue(link.is_symlink())
        self.assertFalse(link.exists())

    def test_write_failure_rolls_back_files_and_assets(self):
        logo = self.source.parent / "logo.png"
        Image.new("RGB", (64, 64)).save(logo)
        self.beat["layers"].append(dict(kind="image", file=logo.name, box=[0, 0, 80, 80], cue=0))
        link = hf.os.link

        def fail_on_report(source, destination):
            if Path(destination).name == "animation.md":
                raise OSError("test write failure")
            return link(source, destination)

        with patch.object(hf.os, "link", side_effect=fail_on_report):
            self.assertIn("test write failure", self.cli("--html-only", fails=True))
        self.assertEqual(list(self.root.iterdir()), [self.source.parent])
        self.assertTrue(logo.is_file())


if __name__ == "__main__":
    unittest.main()
