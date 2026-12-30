"""Verify the Pages allowlist, local links and actual public video encodes."""
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT/"site"
FILMS = {"north": (720, 1280, 10), "form": (720, 1280, 6), "orbit": (720, 1280, 8),
         "panorama": (1920, 960, 10), "review-demo": (1280, 720, 12)}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.references = []
        self.films = set()

    def handle_starttag(self, tag, attrs):
        info = dict(attrs)
        if "id" in info:
            self.ids.add(info["id"])
        for attr in ("src", "href", "poster"):
            if info.get(attr):
                self.references.append(info[attr])
        if "data-film" in info:
            self.films.add(info["data-film"])
            if info["href"] != "media/"+info["data-film"]+".mp4":
                raise ValueError("Invalid movie fallback")


class Showcase(unittest.TestCase):
    def test_public_allowlist(self):
        expected = {"index.html", "studio.css", "studio.js", "mark.svg"}
        expected.update(f"media/{film}.{ext}" for film in FILMS for ext in ("mp4", "jpg"))
        self.assertFalse(SITE.is_symlink())
        files = set()
        for item in SITE.rglob("*"):
            self.assertFalse(item.is_symlink(), item)
            if item.is_file() and item.name != ".DS_Store":
                files.add(item.relative_to(SITE).as_posix())
        self.assertEqual(files, expected)

    def test_references(self):
        page = Page()
        page.feed((SITE/"index.html").read_text(encoding="utf-8"))
        self.assertEqual(page.films, set(FILMS)-{"panorama"})
        for url in page.references:
            target = urlsplit(url)
            if target.hostname:
                self.assertEqual(target.scheme, "https")
                self.assertEqual(target.hostname, "github.com")
                if "/blob/main/" in target.path:
                    self.assertTrue((ROOT/target.path.split("/blob/main/", 1)[1]).is_file(), url)
            elif target.path:
                self.assertTrue((SITE/target.path).is_file(), url)
            else:
                self.assertIn(target.fragment, page.ids)

    def test_english_default_and_language_switch(self):
        html = (SITE/"index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en">', html)
        self.assertIn('aria-label="Switch to Russian"', html)
        subprocess.run(["node", str(ROOT/"tests/ci_support/site_language.cjs")], check=True)

    def test_public_media(self):
        for name, (width, height, duration) in FILMS.items():
            with self.subTest(film=name):
                movie = SITE/"media"/(name+".mp4")
                data = json.loads(subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(movie)]))
                video, = [s for s in data["streams"] if s["codec_type"] == "video"]
                self.assertEqual((video["codec_name"], video["pix_fmt"]), ("h264", "yuv420p"))
                self.assertEqual((video["width"], video["height"]), (width, height))
                self.assertAlmostEqual(float(data["format"]["duration"]), duration, delta=.06)
                self.assertEqual([s["codec_name"] for s in data["streams"] if s["codec_type"] == "audio"],
                                 ["aac"] if name=="north" else [])
                self.assertLess(movie.stat().st_size, 5*1024**2)
                raw = movie.read_bytes()
                self.assertTrue(0 < raw.find(b"moov") < raw.find(b"mdat"))
                self.assertEqual(movie.with_suffix(".jpg").read_bytes()[:3], b"\xff\xd8\xff")
