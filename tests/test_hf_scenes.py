"""Offline HyperFrames scene authoring, validation and editable HTML round trips."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import hyperframes as hf


def scene(kind="diagram", count=2):
    items = [dict(label=f"R&D {i}", detail="x < y") for i in range(count)]
    for i, item in enumerate(items):
        if kind == "chart":
            item.update(value=i, unit="%")
        elif kind in ("comparison", "infographic"):
            item.update(value=f"<b>{i}")
    return dict(type=kind, title="План </title>", brand="<script>", items=items)


class Scenes(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "scene.json"
        self.out = self.root / "result"
        for target in ("subprocess.Popen", "socket.create_connection"):
            guard = patch(target, side_effect=AssertionError(target))
            guard.start()
            self.addCleanup(guard.stop)

    def cli(self, source, out, *options, fails=False):
        argv = ["hyperframes.py", "scene", "--spec", str(source), "--out", str(out), "--html-only", *options]
        log = StringIO()
        with patch.object(sys, "argv", argv), redirect_stderr(log), redirect_stdout(log):
            if not fails:
                return hf.main()
            with self.assertRaises(SystemExit) as exc:
                hf.main()
            self.assertEqual(exc.exception.code, 2, log.getvalue())

    def test_html_only_reusable_specs_and_escaped_text(self):
        for kind, count in (("diagram", 5), ("chart", 5), ("comparison", 2),
                            ("walkthrough", 4), ("infographic", 3)):
            with self.subTest(kind=kind):
                source = dict(scene(kind, count), fps=25, width=720)
                self.source.write_text(json.dumps(source))
                out = self.root / kind
                self.cli(self.source, out)
                self.assertEqual({p.name for p in out.iterdir()}, {"index.html", "card.json"})
                self.assertEqual(out.stat().st_mode & 0o077, 0)
                html = (out / "index.html").read_text(encoding="utf-8")
                for token in ("План", "&lt;/title&gt;", "&lt;script&gt;", "R&amp;D", "x &lt; y",
                              'data-fps="25"', 'data-height="1280"', 'data-width="720"', "data-no-timeline"):
                    self.assertIn(token, html)
                if kind in ("comparison", "infographic"):
                    self.assertIn("&lt;b&gt;", html)
                self.assertNotRegex(html.lower(), r"<script|@import|https?://|file:|javascript:")
                card = json.loads((out / "card.json").read_bytes())
                cues = [item["cue"] for item in card["items"]]
                self.assertEqual(count, len(cues))
                self.assertEqual(cues, sorted(set(cues)))
                self.assertTrue(0 <= cues[0] < cues[-1] <= card["duration"] - .5)
                copy = self.root / (kind + "-copy")
                self.cli(out / "card.json", copy)
                self.assertEqual(html, (copy / "index.html").read_text(encoding="utf-8"))

    def test_explicit_cues_and_percentage_scale(self):
        items = [dict(label="A", value=15, unit="%", cue=0), dict(label="B", value=60, unit="%", cue=1.5)]
        spec, page = hf.scene_composition(dict(type="chart", title="Share", duration=2, items=items))
        self.assertEqual([item["cue"] for item in spec["items"]], [0, 1.5])
        self.assertRegex(page, r"width:\s*60(?:\.0+)?%")
        self.assertRegex(page, r"animation-delay:\s*1\.50*s")

    def test_project_rate_and_explicit_layout(self):
        source = dict(scene(), duration=1.145, fps=30)
        spec, page = hf.scene_composition(source, fps=25, layout="compact")
        self.assertEqual((spec["fps"], spec["duration"], spec["layout"]), (25, 29/25, "compact"))
        self.assertIn('data-fps="25"', page)
        self.assertIn('class="compact"', page)
        _, page = hf.scene_composition(dict(source, layout="lower"), layout="compact")
        self.assertIn('class="lower"', page)

    def test_only_overlapping_captions_including_karaoke_affect_placement(self):
        (self.root / "plate.png").touch()
        project = dict(version=2, fps=25, clips=[
            dict(kind="text", id="base", track=0, at=0, duration=6, text="Intro"),
            dict(kind="image", id="first", track=2, at=0, duration=4, path="plate.png", y=.19, karaoke=True),
            dict(kind="text", id="second", track=2, at=4, duration=2, text="End", y=.7, caption=True),
        ])
        self.source.write_text(json.dumps(project))
        preview, _ = hf.scene_composition(scene())
        self.assertNotIn("layout", preview)
        with patch("project.media_info", return_value={"kind": "image"}), \
                patch.object(hf, "render", side_effect=lambda folder, spec: (folder/"insert.mp4").touch()):
            hf.create(self.out, scene=preview, project=self.source, at=0)
        card = json.loads((self.out/"card.json").read_text())
        self.assertEqual((card["fps"], card["layout"]), (25, "lower"))
        copy = json.loads((self.out/"project.json").read_text())
        self.assertEqual(copy["clips"][-1]["track"], 1)
        self.assertEqual(json.loads(self.source.read_text()), project)

    def test_cli_errors_do_not_create_or_replace_output(self):
        for invalid in ("{", "null", json.dumps(scene()) + " "*65536):
            self.source.write_text(invalid)
            self.cli(self.source, self.out, fails=True)
            self.assertFalse(self.out.exists())
        self.source.write_text(json.dumps(scene()))
        self.cli(self.source, self.out, "--at", "0", fails=True)
        self.assertFalse(self.out.exists())
        self.out.mkdir()
        self.cli(self.source, self.out, fails=True)
        self.assertEqual(list(self.out.iterdir()), [])
        link = self.root / "link"
        link.symlink_to(self.root / "missing")
        self.cli(self.source, link, fails=True)
        self.assertTrue(link.is_symlink())
        self.assertFalse(link.exists())

    def test_reject_invalid_scene_fields(self):
        for change in (dict(type="../chart"), dict(title=" "), dict(title="x"*49), dict(brand="a\0b"),
                       dict(accent="red;display:none"), dict(background="#aaa"), dict(width=720.0),
                       dict(fps=True), dict(duration=float("nan")), dict(duration=11), dict(html="<b>"),
                       dict(items=[]), dict(items=[None, {}]), dict(layout='"><script>')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                hf.scene_composition(dict(scene(), **change))
        for kind, count in (("chart", 1), ("diagram", 6), ("walkthrough", 5),
                            ("comparison", 3), ("infographic", 4)):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                hf.scene_composition(scene(kind, count))

    def test_reject_invalid_items_and_timing(self):
        for kind, first, second in (
            ("chart", dict(value=True), {}), ("chart", dict(value=-1), {}), ("chart", dict(value="5"), {}),
            ("chart", dict(value=float("inf")), {}), ("chart", {}, dict(value=0)),
            ("chart", dict(unit="kg"), {}), ("diagram", dict(value=1), {}),
            ("comparison", dict(value=4), {}), ("infographic", dict(value=""), {}),
            ("walkthrough", dict(src="file:private"), {}), ("diagram", dict(detail="a"*41), {}),
            ("diagram", dict(label=""), {}), ("diagram", dict(label="a"*27), {}),
            ("diagram", dict(cue=0), {}), ("diagram", dict(cue=.3), dict(cue=.3)),
            ("diagram", dict(cue=1), dict(cue=.2)), ("diagram", dict(cue=0), dict(cue=3.6)),
        ):
            spec = scene(kind)
            spec["items"][0].update(first)
            spec["items"][1].update(second)
            with self.subTest(kind=kind, first=first, second=second), self.assertRaises(ValueError):
                hf.scene_composition(spec)
