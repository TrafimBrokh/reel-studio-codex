"""Marked screenshot revisions remain editable and render at the reviewed coordinates."""
import base64
import copy
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import markup
from project import validate
from timeline import render


def encode(image, fmt="PNG"):
    stream = io.BytesIO()
    image.save(stream, fmt, quality=98)
    return base64.b64encode(stream.getvalue()).decode("ascii")


class Revisions(unittest.TestCase):
    def setUp(self):
        self.base = dict(version=2, fps=25, width=320, height=160, custom="keep", clips=[
            dict(kind="text", track=1, id="title", text="Hello", at=0, duration=1,
                 x=.1, y=.25, keyframes=[{"t":.8, "x":.3, "opacity":.8}])])
        self.clean = Image.new("RGB", (160,80), "#303030")
        self.marked = self.clean.copy()
        ImageDraw.Draw(self.marked).ellipse((96,32,143,63), outline="red", width=4)
        self.note = dict(screenshot=encode(self.marked), at=.4, prompt="Перемести заголовок сюда")

    def test_move_path_and_add(self):
        original = copy.deepcopy(self.base)
        edited = markup.revise(self.base, [self.note, dict(self.note, prompt='Add text "SALE"', at=.822)])
        self.assertEqual(self.base, original)
        self.assertEqual(edited["custom"], "keep")
        moved, added = validate(edited, ".")["clips"]
        self.assertAlmostEqual(moved["x"], .65)
        self.assertAlmostEqual(moved["keyframes"][0]["x"], .85)
        self.assertAlmostEqual(moved["y"], .6)
        self.assertEqual(moved["keyframes"][0]["opacity"], .8)
        self.assertEqual((added["at"], added["duration"], added["text"]), (.84, .16, "SALE"))
        self.assertAlmostEqual(added["x"], .75)
        self.assertAlmostEqual(added["y"], .6)
        self.assertGreater(added["track"], moved["track"])

    def test_difference_excludes_existing_red_and_color_filters_another_mark(self):
        ImageDraw.Draw(self.clean).rectangle((0,0,50,45), fill="red")
        marked = self.clean.copy()
        ImageDraw.Draw(marked).rectangle((60,10,99,29), outline="#04e9fd", width=3)
        note = dict(self.note, prompt="Добавь текст «Сегодня»", clean=encode(self.clean), screenshot=encode(marked))
        title = markup.revise(self.base, [note])["clips"][-1]
        self.assertEqual((title["text"], title["x"], title["y"]), ("Сегодня", .5, .25))
        ImageDraw.Draw(marked).rectangle((104,22,143,41), outline="red", width=3)
        note["screenshot"] = encode(marked)
        with self.assertRaises(ValueError):
            markup.revise(self.base, [note])
        title = markup.revise(self.base, [dict(note, color="#04E9FD")])["clips"][-1]
        self.assertEqual((title["x"], title["y"]), (.5,.25))
        jpg = dict(self.note, screenshot=encode(self.marked, "JPEG"))
        self.assertAlmostEqual(markup.revise(self.base, [jpg])["clips"][0]["y"], .6, delta=.02)

    def test_reject_unsafe_and_ambiguous_notes(self):
        for bad in (dict(path="elsewhere"), dict(screenshot="https://invalid"), dict(clean="file:///tmp/x"),
                    dict(color="purple"), dict(clip="missing"), dict(prompt="don't blur"),
                    dict(at=1), dict(duration=.1), dict(screenshot=encode(self.clean)),
                    dict(clean=self.note["screenshot"]), dict(clean=encode(self.clean.resize((320,160)))),
                    dict(screenshot=encode(self.marked.resize((160,160))))):
            with self.subTest(bad=list(bad)), self.assertRaises(ValueError):
                markup.revise(self.base, [dict(self.note, **bad)])
        with self.assertRaises(ValueError):
            markup.revise(self.base, [self.note]*9)
        self.base["clips"].append(dict(self.base["clips"][0], id="other"))
        with self.assertRaises(ValueError):
            markup.revise(self.base, [self.note])
        edited = markup.revise(self.base, [dict(self.note, clip="other", prompt="Move title here")])
        self.assertEqual(edited["clips"][0], self.base["clips"][0])

    def test_blur_transform_offset_and_silent_patch(self):
        self.base["clips"].insert(0, dict(kind="video", id="shot", track=0, path="v.mp4", at=.2,
                                         duration=.48, speed=2, offset=.3, scale=2, x=.25,
                                         keyframes=[{"t":.32, "volume":.75}]))
        note = dict(self.note, prompt="Размой выделенную область")
        shot, patch, title = markup.revise(self.base, [note])["clips"]
        self.assertEqual((shot["id"], title["id"], patch["effect"]), ("shot", "title", "blur"))
        self.assertEqual((patch["at"], patch["duration"], patch["volume"], patch["keyframes"]), (.4,.28,0,[]))
        self.assertAlmostEqual(patch["offset"], .7)
        self.assertAlmostEqual(patch["maskPath"][0][0], .675)
        self.assertAlmostEqual(patch["maskPath"][0][1], .45)
        for key in ("fadeIn", "rotation"):
            modified = copy.deepcopy(self.base)
            modified["clips"][0].update({key:1}, scale=.2)
            with self.assertRaises(ValueError):
                markup.revise(modified, [note])

    def test_blur_ignores_dormant_strength_and_keeps_source_keys(self):
        shot = dict(kind="video", id="shot", track=0, path="v.mp4", at=0, duration=1,
                    effect="none", strength=0, keyframes=[{"t":.6, "strength":0, "volume":.75}])
        self.base["clips"] = [shot]
        original, patch = markup.revise(self.base, [dict(self.note, prompt="Blur this area")])["clips"]
        self.assertEqual(original, shot)
        self.assertEqual((patch["effect"], patch["strength"], patch["keyframes"]), ("blur", 1, []))
        shot["keyframes"][0]["scale"] = 2
        with self.assertRaises(ValueError):
            markup.revise(self.base, [dict(self.note, prompt="Blur this area")])

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires Core Image")
    def test_cli_and_render_masked_pixels(self):
        with tempfile.TemporaryDirectory(prefix="marked shot ") as folder:
            root = Path(folder)
            # A square still centered within a landscape canvas.
            stripes = Image.new("RGB", (160,160), "black")
            for x in range(0,160,4):
                ImageDraw.Draw(stripes).rectangle((x,0,x+1,159), fill="white")
            stripes.save(root/"fine detail.png")
            canvas = Image.new("RGB", (320,160))
            canvas.paste(stripes, (80,0))
            canvas.save(root/"before.png")
            ImageDraw.Draw(canvas).rectangle((160,16,223,79), outline="lime", width=3)
            canvas.save(root/"after.png")
            self.base["clips"] = [dict(kind="image", id="still", path="fine detail.png", fit="contain",
                                       track=0, at=0, duration=.4, strength=0)]
            source, out = root/"input.json", root/"version 2"/"edit.json"
            source.write_text(json.dumps(self.base))
            cmd = [sys.executable, "-B", str(SCRIPTS/"markup.py"), str(source), str(root/"after.png"),
                   "--clean", str(root/"before.png"), "--prompt", "Blur this area", "--at", ".08",
                   "--duration", ".2", "--out", str(out)]
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
            revised = json.loads(out.read_text())
            self.assertEqual(json.loads(source.read_text()), self.base)
            self.assertEqual(revised["custom"], "keep")
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            video = render(revised, out.parent, root/"preview")
            pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(video), "-pix_fmt", "gray",
                                              "-f", "rawvideo", "-"])
            def contrast(frame, x, y):
                index = frame*320*160 + y*320 + x
                sample = pixels[index:index+24]
                return max(sample) - min(sample)
            for frame in (1, 7):
                self.assertGreater(contrast(frame, 180, 48), 180)
            for frame in (2, 4, 6):
                self.assertLess(contrast(frame, 180, 48), 70)
                self.assertGreater(contrast(frame, 100, 48), 180)
                self.assertGreater(contrast(frame, 180, 116), 180)


if __name__ == "__main__":
    unittest.main()
