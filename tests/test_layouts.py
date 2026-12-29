"""Offline geometry, editor and render checks for editable layouts."""
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import tool_layouts as layouts
from compositor import render_video
from project import validate


class LayoutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="layout test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = dict(version=2, width=120, height=160, fps=25, clips=[])
        self.paths = ["striped image.png", "blue.png", "white.png", "green.png"]
        for path, color in zip(self.paths, ("red", "blue", "white", "lime")):
            image = Image.new("RGB", (240, 160), color)
            if path == self.paths[0]:
                image.paste("lime", (60, 0, 180, 160))
            image.save(self.root/path)

    def test_cells_match_masks(self):
        for preset, (_, rects) in layouts.PRESETS.items():
            for source in ((90, 160), (160, 90), (2000, 100)):
                for rect in rects:
                    with self.subTest(preset=preset, source=source, rect=rect):
                        frame = layouts.framing(self.project, source, rect)
                        x, y, w, h = rect
                        self.assertAlmostEqual(frame["x"], x+w/2)
                        self.assertAlmostEqual(frame["y"], y+h/2)
                        scale = frame["scale"]
                        self.assertTrue(.05 <= scale <= 5)
                        sw, sh = scale, scale
                        if frame["fit"] == "contain":
                            fit = min(120/source[0], 160/source[1])
                            sw *= source[0]*fit/120
                            sh *= source[1]*fit/160
                        if "maskPath" in frame:
                            (x1, y1), _, (x2, y2), _ = frame["maskPath"]
                            sw *= x2-x1
                            sh *= y2-y1
                        self.assertAlmostEqual(sw, w)
                        self.assertAlmostEqual(sh, h)

    def test_editor_add_and_replace(self):
        session = SimpleNamespace(assets=set(self.paths), root=self.root)
        old = dict(id="old", kind="text", text="Hello", track=1, at=0, duration=2, custom=True)
        self.project.update(clips=[old], markers=[dict(at=.2, label="A")], trackSettings={"3":{"hidden":True}})
        data = dict(action="add", project=self.project, paths=self.paths, preset="grid",
                    at=.159, duration=.201, locked=[2])
        result = layouts.handle(session, data)
        project = result["project"]
        self.assertEqual(self.project["clips"], [old])
        self.assertEqual(project["clips"][0], old)
        self.assertEqual(project["markers"], self.project["markers"])
        self.assertEqual([c["track"] for c in project["clips"][1:]], [4,5,6,7])
        self.assertTrue(all((c["at"], c["duration"], c["volume"]) == (.16, .2, 0)
                            for c in project["clips"][1:]))
        change = dict(action="replace", project=project, id=result["focus"], paths=[self.paths[-1]])
        replaced = layouts.handle(session, change)["project"]
        self.assertEqual(replaced["clips"][2:], project["clips"][2:])
        self.assertEqual(replaced["clips"][1], dict(project["clips"][1], path=self.paths[-1]))
        self.assertEqual(project["clips"][1]["path"], self.paths[0])
        for bad in (dict(change, locked=[4]), dict(change, paths=["../unregistered.png"]),
                    dict(data, paths=self.paths[:3]), dict(data, locked=list(range(4,32)))):
            with self.assertRaises(ValueError):
                layouts.handle(session, bad)

    def test_cli_mixed_sources_and_path_rebasing(self):
        movie = self.root / "video sample.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x96:r=25:d=1",
                        "-c:v", "libx264", str(movie)], check=True)
        src = self.root/"original.json"
        src.write_text(json.dumps(self.project))
        target = self.root/"new folder"/"edit.json"
        args = [sys.executable, "-B", str(S/"tool_layouts.py"), "add", str(src), "pip-br", movie.name,
                self.paths[0], "--offsets", ".4", "0", "--duration", ".6", "-o", str(target)]
        subprocess.run(args, cwd=self.root.parent, check=True, capture_output=True)
        added = json.loads(target.read_text())
        cells = validate(added, target.parent)["clips"]
        self.assertEqual((cells[0]["path"], cells[0]["offset"]), (str(movie.resolve()), .4))
        self.assertEqual((cells[1]["x"], cells[1]["y"]), (.8, .8))
        self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
        self.assertEqual(json.loads(src.read_text()), self.project)
        out = self.root/"swapped.json"
        subprocess.run([sys.executable, "-B", str(S/"tool_layouts.py"), "replace", str(target),
                        cells[0]["id"], "../white.png", "-o", str(out)], check=True, capture_output=True)
        swapped = json.loads(out.read_text())
        self.assertEqual(swapped["clips"][0]["path"], "white.png")
        self.assertEqual(validate(swapped, self.root)["clips"][1], cells[1])
        with self.assertRaises(ValueError):
            layouts.compose(added, target.parent, dict(action="replace", id=cells[0]["id"],
                            paths=["../video sample.mp4"], offsets=[.8]))

    @unittest.skipUnless(platform.system() == "Darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_rendered_boundaries_and_center_crop(self):
        for i, preset in enumerate(("horizontal", "grid", "pip-br"), 1):
            count = len(layouts.PRESETS[preset][1])
            data = dict(action="add", paths=self.paths[:count], preset=preset, at=i/25, duration=1/25)
            self.project = layouts.compose(self.project, self.root, data)["project"]
        path = self.root/"render.mp4"
        render_video(validate(self.project, self.root), path)
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path),
                                       "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
        self.assertEqual(len(raw), 4*120*160*3)
        frames = Image.frombytes("RGB", (120, 4*160), raw)
        red, green, blue, white = (255,0,0), (0,255,0), (0,0,255), (255,255,255)
        for t, x, y, want in [(0, 10, 40, (16,20,28)), (1, 10, 40, red), (1, 60, 40, green),
                               (1, 60, 120, blue), (2, 30, 40, green), (2, 90, 40, blue),
                               (2, 30, 120, white), (2, 90, 120, green), (3, 60, 40, green),
                               (3, 96, 128, blue), (3, 62, 128, green)]:
            got = frames.getpixel((x, y+160*t))
            self.assertTrue(all(abs(a-b) < 18 for a,b in zip(got, want)), (t, x, y, got, want))


if __name__ == "__main__":
    unittest.main()
