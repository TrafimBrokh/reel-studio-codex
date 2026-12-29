"""Portable title settings and actual Pillow rasterization."""
from pathlib import Path
import sys
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import local_fonts
from compositor import _text
from project import validate


class TitleStyle(unittest.TestCase):
    def title(self, style=None):
        c = dict(kind="text", text="Hello", track=1, id="t", at=0, duration=1)
        if style is not None:
            c["titleStyle"] = style
        return validate(dict(version=2, clips=[c]), Path("."))["clips"][0]

    def test_roundtrip(self):
        style = dict(family="Georgia", bold=False, outline=.02, shadow=.1)
        clip = self.title(style)
        self.assertEqual(clip["titleStyle"], style)
        self.assertNotIn("titleStyle", self.title())
        self.assertNotIn("path", self.title(dict(style, path="/bad"))["titleStyle"])

    def test_unsafe_values(self):
        for style in ([], dict(family="../../secret.ttf"), dict(family="/bad"),
                      dict(bold=1), dict(outline=.26), dict(shadow=float("nan"))):
            with self.subTest(style=style), self.assertRaises(ValueError):
                self.title(style)

    def test_native_layers(self):
        plain = self.title(dict(family="Absent Family", outline=0))
        if not local_fonts.installed():
            self.skipTest("Install Arial or DejaVu Sans")
        self.assertTrue(Path(local_fonts.resolve(plain["titleStyle"])).is_file())
        base = _text(plain, 1080)
        self.assertTrue(any(base[0][3::4]))
        for style in (dict(outline=.05), dict(outline=0, shadow=.1)):
            layer = _text(self.title(style), 1080)
            self.assertGreater(layer[1][0], base[1][0])
            self.assertGreater(sum(layer[0][3::4]), sum(base[0][3::4]))


if __name__ == "__main__":
    unittest.main()
