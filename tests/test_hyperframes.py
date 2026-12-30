"""HyperFrames authoring and timeline tests without network, npm or an installed renderer."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import hyperframes as hf


class Cards(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root/"output"
        self.source = self.root/"base.json"
        self.data = dict(version=2, fps=25, clips=[
            dict(kind="text", id="hf-0", text="Start", at=0, duration=5, track=0),
            dict(kind="text", id="subtitle", caption=True, text="Here", at=2, duration=2, track=3)
        ], trackSettings={"1": {"hidden": True}}, referenceLinks=[dict(path="refs/test.mov")])

    def test_html_only_escapes_text_and_uses_no_network(self):
        with patch.object(hf, "node_bin", side_effect=AssertionError):
            hf.create(self.out, value="<script>", label="A & B", brand="</title>", html_only=True)
        self.assertEqual({f.name for f in self.out.iterdir()}, {"index.html", "card.json"})
        page = (self.out/"index.html").read_text()
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("A &amp; B", page)
        self.assertIn("&lt;/title&gt;", page)
        for word in ("<script", "http:", "https:", "url(", "@import"):
            self.assertNotIn(word, page)
        self.assertIn('class="title"', page)
        self.assertIn('data-no-timeline', page)
        with self.assertRaises(FileExistsError):
            hf.create(self.out, value="cut", label="intro", html_only=True)

    def test_metric_rounds_duration_to_frames(self):
        spec, page = hf.composition("72%", "за день", duration=1.145, progress=.72,
                                    fps=25, width=720, accent="#A3FF00")
        self.assertEqual(spec["duration"], 29/25)
        for item in ('class="metric"', 'data-height="1280"', 'data-fps="25"', '#A3FF00',
                     'rotate(259.20000deg)', 'stroke-dashoffset: 280.00000'):
            self.assertIn(item, page)

    def test_reject_bad_inputs_before_render(self):
        for args in (dict(progress=1.01), dict(progress=False), dict(progress=float("nan")),
                     dict(duration=0), dict(duration=float("inf")), dict(brand="\x00"),
                     dict(width=720.0), dict(accent="red;display:none"), dict(background="#AAA"),
                     dict(label=""), dict(value="X"*20), dict(at=0),
                     dict(project=self.source, html_only=True, at=1), dict(project=self.source)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                hf.create(self.out, **dict({"value": "1", "label": "test"}, **args))
        self.assertFalse(self.out.exists())

    def test_non_destructive_insert_and_caption_track(self):
        self.data["clips"][0]["audioFx"] = {"original": "clip.wav"}
        self.source.write_text(json.dumps(self.data))

        def render(folder, spec):
            self.assertEqual(spec["fps"], 25)
            self.assertTrue((folder/"index.html").is_file())
            (folder/"insert.mp4").write_bytes(b"fixture")
        with patch.object(hf, "render", side_effect=render):
            hf.create(self.out, value="A", label="one", project=self.source, at=1.11, duration=2)
        self.assertEqual(json.loads(self.source.read_text()), self.data)
        copy = json.loads((self.out/"project.json").read_text())
        self.assertEqual(copy["clips"][-1], dict(id="hf-1", kind="video", path="insert.mp4",
                         volume=0, fit="contain", duration=2, at=1.12, track=2))
        self.assertEqual(copy["referenceLinks"][0]["path"], "../refs/test.mov")
        self.assertEqual(copy["clips"][0]["audioFx"]["original"], "../clip.wav")

    def test_legacy_locks_are_respected(self):
        self.data["lockedTracks"] = ["2"]
        self.source.write_text(json.dumps(self.data))
        with self.assertRaisesRegex(ValueError, "dialogue captions"):
            hf.create(self.out, value="A", label="one", project=self.source, at=1, duration=2)

    def test_reuse_insert_lane_between_captions(self):
        clips = self.data["clips"]
        clips.append(dict(kind="video", id="hf-1", track=2, volume=0, at=0, duration=2))
        with self.assertRaisesRegex(ValueError, "dialogue captions"):
            hf.attach(self.source, self.data, self.data, self.out, 1, 2)
        result = hf.attach(self.source, self.data, self.data, self.out, 2, 2)
        self.assertEqual(result["clips"][-1]["track"], 2)

    def test_do_not_extend_edit_or_hide_captions(self):
        self.data["clips"][1]["track"] = 2
        self.source.write_text(json.dumps(self.data))
        for at, message in ((3, "fits inside"), (1, "dialogue captions")):
            with self.assertRaisesRegex(ValueError, message):
                hf.create(self.out, value="A", label="one", project=self.source, at=at, duration=3)
        self.assertFalse(self.out.exists())

    def test_failure_leaves_no_partial_output(self):
        with patch.object(hf, "render", side_effect=ValueError("lint failed")):
            with self.assertRaisesRegex(ValueError, "lint failed"):
                hf.create(self.out, value="A", label="one")
        self.assertFalse(self.out.exists())

    def test_lint_before_local_render(self):
        self.out.mkdir()
        (self.out/"node_modules/.bin").mkdir(parents=True)
        (self.out/"node_modules/.bin/hyperframes").touch()
        (self.out/"node_modules/hyperframes").mkdir()
        (self.out/"node_modules/hyperframes/package.json").write_text(json.dumps({"version": hf.VERSION}))
        env = dict(HYPERFRAMES_BROWSER_PATH=sys.executable)
        with patch.object(hf, "RUNTIME", self.out), patch.object(hf, "environment", return_value=env), \
                patch.object(hf.subprocess, "run") as call, patch.object(hf, "verify") as verify:
            call.return_value = subprocess.CompletedProcess("lint", 0, stdout='{"ok": false}')
            with self.assertRaisesRegex(ValueError, "lint failed"):
                hf.render(self.root, {"fps": 30})
            self.assertEqual(call.call_count, 1)
            verify.assert_not_called()
            call.return_value = subprocess.CompletedProcess("lint", 0, stdout='{"ok": true}')
            hf.render(self.root, {"fps": 30})
            self.assertEqual([x.args[0][1] for x in call.call_args_list], ["lint", "lint", "render"])
            verify.assert_called_once_with(self.root/"insert.mp4", {"fps": 30})

    def test_reject_wrong_encode(self):
        spec = dict(width=720, fps=30, duration=2)
        video = dict(codec_name="h264", codec_type="video", width=720, height=1280,
                     duration="2.000", nb_frames="60")
        with patch.object(hf, "run") as probe:
            probe.return_value.stdout = json.dumps(dict(streams=[video]))
            hf.verify(self.out, spec)
            for streams in ([video, dict(codec_type="audio")], [dict(video, nb_frames="62")],
                            [dict(video, width=1080)], [dict(video, duration="2.3")]):
                probe.return_value.stdout = json.dumps(dict(streams=streams))
                with self.assertRaises(ValueError):
                    hf.verify(self.out, spec)

    def test_lockfile_and_package_agree(self):
        manifest = json.loads((hf.ASSETS/"package.json").read_text())
        lock = json.loads((hf.ASSETS/"package-lock.json").read_text())["packages"]
        self.assertEqual(manifest["dependencies"], {"hyperframes": hf.VERSION})
        self.assertEqual(lock[""]["dependencies"], manifest["dependencies"])
        self.assertEqual(lock["node_modules/hyperframes"]["version"], hf.VERSION)
        for path, entry in lock.items():
            if path:
                self.assertTrue(entry["resolved"].startswith("https://registry.npmjs.org/"))
                self.assertIn("integrity", entry)


if __name__ == "__main__":
    unittest.main()
