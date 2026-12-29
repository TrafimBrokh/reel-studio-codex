"""Cross-project motion reuse without launching Remotion or touching the user library."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import motion
import motion_presets as presets
import tool_motion_presets
from project import validate


class Presets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="motion test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.library = self.root / "my library"
        self.src = self.root / "source.json"
        self.dest = self.root / "destination.json"
        self.out = self.root / "new edit"
        self.layer = self.root / "layer"
        self.layer.mkdir()
        Image.new("RGB", (20, 20)).save(self.root / "still image.png")
        self.timeline = dict(version=2, fps=24, clips=[
            dict(id="a", kind="image", path="still image.png", at=1, track=0,
                 duration=2, x=.1, fadeIn=.2, fadeOut=.4,
                 keyframes=[dict(t=1, x=.5, scale=1.2), dict(t=2, x=.8, opacity=0)])])
        self.target = dict(version=2, fps=60, width=1280, height=720, custom="retained", clips=[
            dict(id="b", kind="text", text="Hello", at=3, duration=4, track=2, fontSize=38),
            dict(id="c", kind="image", path="still image.png", at=0, duration=1, track=0)])
        self.src.write_text(json.dumps(self.timeline))
        self.dest.write_text(json.dumps(self.target))

    def command(self, *args):
        with patch.object(sys, "argv", ["presets", "--library", str(self.library), *map(str, args)]):
            presets.main()

    def prepare_layer(self, jsx=None):
        _, props = motion.prepare({"fps": 24}, {"items": [
            {"kind": "lower-third", "at": 1, "duration": 1, "text": "Guest"},
            {"kind": "list", "at": 2, "duration": 1, "rows": ["A", dict(text="B", delay=.5)]}]})
        motion.write_json(props, self.layer / "props.json")
        (self.layer / "overlay.jsx").write_bytes(
            jsx if jsx is not None else (motion.TEMPLATE / "overlay.jsx").read_bytes())

    def test_native_retime_portability_and_no_overwrite(self):
        self.command("save", "Наезд", "--project", self.src, "--clip", "a")
        preset = presets.load(self.library, "Наезд")
        self.assertNotIn("path", preset["motion"])
        self.assertNotIn("id", preset["motion"])
        self.assertEqual(list(presets.listing(self.library)), [("Наезд", "native")])
        self.command("apply", "Наезд", self.dest, "--clip", "b", "--text", "Hello again",
                     "--color", "#123456", "--out", self.out)
        result = presets.read(self.out / "project.json")
        validate(result, self.out)
        first, second = result["clips"]
        self.assertEqual([k["t"] for k in first["keyframes"]], [2, 4])
        self.assertEqual((first["x"], first["fadeIn"], first["fadeOut"]), (.1, .4, .8))
        self.assertEqual((first["text"], first["color"], first["fontSize"]), ("Hello again", "#123456", 38))
        self.assertEqual((first["id"], first["track"], first["at"]), ("b", 2, 3))
        self.assertEqual(result["custom"], "retained")
        self.assertEqual((self.out / second["path"]).resolve(), self.root / "still image.png")
        self.assertEqual(presets.read(self.dest), self.target)
        with self.assertRaises(FileExistsError):
            presets.save(self.library, "Наезд", preset)

    def test_native_preserves_muted_video_and_effect_settings(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=25:d=1",
                        "-f", "lavfi", "-i", "anullsrc=d=1", "-c:v", "libx264", "-c:a", "aac",
                        str(self.root / "muted shot.mp4")], check=True)
        video = dict(id="v", track=0, kind="video", path="muted shot.mp4", at=0, duration=1,
                     volume=0, effect="mono", strength=.3, brightness=.8, saturation=.5, contrast=1.2,
                     keyframes=[dict(t=.5, brightness=1.2, x=.8), dict(t=.75, strength=.5)])
        self.dest.write_text(json.dumps(dict(version=2, fps=25, clips=[video])))
        self.command("save", "push", "--project", self.src, "--clip", "a")
        self.command("apply", "push", self.dest, "--clip", "v", "--out", self.out)
        clip = validate(presets.read(self.out / "project.json"), self.out)["clips"][0]
        for field in ("volume", "effect", "strength", "brightness", "saturation", "contrast"):
            self.assertEqual(clip[field], video[field])
        self.assertEqual(clip["keyframes"], [dict(t=.5, x=.5, scale=1.2, brightness=1.2),
                                             dict(t=.75, strength=.5), dict(t=1, x=.8, opacity=0)])

    def test_native_filters_legacy_keys_and_retimes_destination_channels(self):
        source = self.timeline["clips"][0]
        source.update(volume=.7, brightness=1.5)
        source["keyframes"].extend([dict(t=0, volume=0), dict(t=1, contrast=.2)])
        preset = presets.capture(validate(self.timeline, self.root), "a")
        motion_data = preset["motion"]
        self.assertNotIn("volume", motion_data)
        self.assertNotIn("brightness", motion_data)
        self.assertEqual(motion_data["keyframes"], source["keyframes"][:2])
        # Older library entries can still carry non-motion channels.
        motion_data.update(volume=.7, brightness=1.5, keyframes=source["keyframes"])
        clip = self.target["clips"][0]
        clip.update(volume=.2, brightness=.4, keyframes=[dict(t=1, x=.3), dict(t=2, volume=1),
                                                        dict(t=2, contrast=1.2), dict(t=4, volume=0)])
        presets.apply_clip(self.target, "b", preset, duration=1)
        self.assertEqual((clip["volume"], clip["brightness"]), (.2, .4))
        self.assertEqual(clip["keyframes"], [dict(t=.5, x=.5, scale=1.2, volume=1, contrast=1.2),
                                             dict(t=1, x=.8, opacity=0, volume=0)])
        validate(self.target, self.root)

    def test_apply_layer_with_new_props_rate_and_timing(self):
        self.prepare_layer()
        self.command("save", "titles", "--motion", self.layer)
        with patch.object(motion, "render", side_effect=lambda _, p, *a, **k: p.touch()):
            self.command("apply", "titles", self.dest, "--at", "1.5", "--duration", "3",
                         "--set", "accent=#FF9900", "--set", "items.0.text=New speaker",
                         "--set", "items.1.rows.1.text=C", "--out", self.out)
        props = presets.read(self.out / "props.json")
        self.assertEqual((props["fps"], props["frames"], props["width"]), (60, 180, 1280))
        self.assertEqual((props["items"][0]["text"], props["accent"]), ("New speaker", "#FF9900"))
        self.assertEqual(props["items"][1]["from"], 90)
        self.assertEqual(props["items"][1]["rows"][1], {"text": "C", "delay": 45})
        layer = presets.read(self.out / "project.json")["clips"][-1]
        self.assertEqual((layer["track"], layer["at"], layer["duration"]), (3, 1.5, 3))
        self.assertEqual(presets.load(self.library, "titles")["props"]["items"][0]["text"], "Guest")

    def test_custom_source_guard_and_exact_snapshot(self):
        source = b"// synthetic standalone source"
        self.prepare_layer(source)
        self.command("save", "custom", "--motion", self.layer, "--composition", "Custom")
        (self.layer / "overlay.jsx").write_bytes(b"// changed")
        command = [sys.executable, "-B", str(S / "motion_presets.py"), "--library", str(self.library)]
        shown = json.loads(subprocess.check_output(command + ["show", "custom"]))
        self.assertEqual(shown["sha256"], hashlib.sha256(source).hexdigest())
        failure = subprocess.run(command + ["apply", "custom", str(self.dest), "--out", str(self.out)],
                                 capture_output=True, text=True)
        self.assertNotEqual(failure.returncode, 0)
        self.assertIn("--trust-jsx", failure.stderr)
        self.assertFalse(self.out.exists())
        with patch.object(motion, "render", side_effect=lambda _, p, *a, **k: p.touch()) as renderer:
            self.command("apply", "custom", self.dest, "--trust-jsx", shown["sha256"],
                         "--set", "items.0.text=New", "--out", self.out)
        self.assertEqual(renderer.call_args.kwargs, {"jsx": source, "composition": "Custom"})
        self.assertEqual((self.out / "overlay.jsx").read_bytes(), source)

    def test_renderer_only_stages_the_passed_source(self):
        target = self.layer / "layer.mov"
        (self.layer / "overlay.jsx").write_bytes(b"// untrusted neighbor")
        props = dict(width=720, height=1280, fps=30, frames=30)
        info = dict(width=720, height=1280, duration=1, alpha=True)
        snapshots = []

        def observe(command, **kwargs):
            snapshots.append((Path(command[2]).read_bytes(), command[3]))

        with patch.object(motion, "RUNTIME", self.root), patch.object(motion, "CLI", self.src), \
                patch.object(motion, "media_info", return_value=info), \
                patch.object(motion.subprocess, "run", side_effect=observe):
            motion.render(props, target, True)
            motion.render(props, target, True, jsx=b"// reviewed", composition="Custom")
        self.assertEqual(snapshots, [((motion.TEMPLATE / "overlay.jsx").read_bytes(), "Motion"),
                                     (b"// reviewed", "Custom")])

    def test_editor_native_only_and_library_guards(self):
        class Session:
            def check(_, project):
                return validate(project, self.root)

        def handle(action, name="move", project=None, clip="b"):
            return tool_motion_presets.handle(Session(), dict(action=action, name=name,
                project=project or self.target, clip=clip))

        with patch.object(presets, "LIBRARY", self.library):
            handle("save", project=self.timeline, clip="a")
            self.prepare_layer(b"// custom")
            presets.save(self.library, "source", presets.capture_layer(self.layer))
            self.assertEqual(handle("list"), {"names": ["move"]})
            motion_data = handle("apply")["motion"]
            self.assertEqual(set(motion_data), set(presets.FIELDS))
            self.assertEqual(motion_data["keyframes"][0]["t"], 2)
            with self.assertRaises(ValueError):
                handle("apply", "source")
            with self.assertRaises(ValueError):
                handle("save", "../bad")
            (self.library / "bad.json").symlink_to(self.library / "move.json")
            with self.assertRaises(ValueError):
                handle("apply", "bad")


if __name__ == "__main__":
    unittest.main()
