"""Check procedural effects without downloading samples or using a sound card."""
import array
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import sfx


class SoundLibrary(unittest.TestCase):
    def test_signals(self):
        with tempfile.TemporaryDirectory() as temp:
            rendered = set()
            for item in sfx.catalog():
                name = item["id"]
                with self.subTest(effect=name):
                    out = sfx.create(name, Path(temp) / "my clips" / (name + ".wav"), duration=.15)
                    with wave.open(str(out), "rb") as audio:
                        self.assertEqual(audio.getparams()[:4], (2, 2, 48000, 7200))
                        raw = audio.readframes(7200)
                    samples = array.array("h", raw)
                    if sys.byteorder == "big":
                        samples.byteswap()
                    self.assertEqual(max(map(abs, samples)), round(32767 * 10**(-6 / 20)))
                    self.assertEqual(list(samples[:2] + samples[-2:]), [0, 0, 0, 0])
                    rendered.add(raw)
            self.assertEqual(len(rendered), 8)

    def test_variation_and_guardrails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            a = sfx.create("click", root / "a.wav", seed=2)
            b = sfx.create("click", root / "b.wav", seed=2)
            c = sfx.create("click", root / "c.wav", seed=1)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            self.assertNotEqual(a.read_bytes(), c.read_bytes())
            with self.assertRaises(FileExistsError):
                sfx.create("wind", a)
            for kwargs in ({"gain_db": 6}, {"duration": 0}, {"duration": float("nan")}):
                with self.assertRaises(ValueError):
                    sfx.create("wind", root / "invalid.wav", **kwargs)
