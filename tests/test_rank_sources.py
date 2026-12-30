"""Source attribution and identity handling for offline post exports."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from rank_outliers import canonical_url, normalize, rank


WATCH = "https://www.youtube.com/watch?v=AbC123-x_yZ"


def picks(rows):
    args = SimpleNamespace(metric="views", min_posts=3, top=20, per_handle=None)
    with redirect_stderr(StringIO()):
        return rank([dict({"handle": "studio"}, **row) for row in rows], args)


class RankSources(unittest.TestCase):
    def test_direct_post_variants_and_trackers(self):
        examples = {
            "https://instagram.com/studio/reels/Ab-12_/?igsh=hidden#x": "https://www.instagram.com/reel/Ab-12_/",
            "https://www.instagram.com/p/ABC/?img_index=2": "https://www.instagram.com/p/ABC/",
            "https://instagram.com/tv/abc": "https://www.instagram.com/tv/abc/",
            "https://m.tiktok.com/@Studio/video/1234?x=1": "https://www.tiktok.com/@studio/video/1234",
            "https://tiktok.com/@studio/photo/5678/#x": "https://www.tiktok.com/@studio/photo/5678",
            "https://m.youtube.com/watch?list=hidden&v=AbC123-x_yZ&si=more": WATCH,
            "https://youtu.be/AbC123-x_yZ?si=hidden": WATCH,
            "https://youtube.com/shorts/AbC123-x_yZ#t": WATCH,
            "https://www.youtube.com/live/AbC123-x_yZ": WATCH,
            "https://youtube.com/embed/AbC123-x_yZ": WATCH,
        }
        for raw, expected in examples.items():
            with self.subTest(raw=raw):
                self.assertEqual(canonical_url(raw), expected)
                self.assertEqual(canonical_url(expected), expected)

    def test_malformed_links_and_redirects(self):
        for raw in (None, {}, [], 1, "file:///local", "http://instagram.com/reel/A/",
                    "https://instagram.com.evil.example/reel/A/", "https://user@instagram.com/p/A/",
                    "https://instagram.com:443/p/A/", "https://instagram.com/p/A/\n",
                    "https://instagram.com/../p/A/", "https://instagram.com/p/%2F/",
                    "https://instagram.com/p/\u0430/", "https://[bad", "https://vm.tiktok.com/token/",
                    "https://tiktok.com/@../video/123", "https://tiktok.com/@studio./video/123",
                    "https://www.tiktok.com/@studio/video/12abc", "https://youtube.com/watch?v=short",
                    WATCH + "&v=", WATCH + "&v=ZZZ123-x_yZ", WATCH + "&a=1" * 64):
            with self.subTest(raw=raw):
                self.assertEqual(canonical_url(raw), "")

    def test_unique_watch_ids_drive_the_median(self):
        result = picks([
            dict(views=120, url=WATCH + "&si=hidden"),
            dict(views=900, url="https://youtu.be/AbC123-x_yZ"),
            dict(views=30, url=WATCH.replace("AbC", "abc")),
            dict(views=10, url=WATCH.replace("AbC", "ABC")),
        ])
        self.assertEqual([p["row"] for p in result], [1, 3, 4])
        self.assertEqual((result[0]["url"], result[0]["breakout"]), (WATCH, 4))
        self.assertFalse(result[0]["low_confidence"])

    def test_aliases_are_local_to_each_account(self):
        result = picks([
            dict(views=80, url="https://instagram.com/p/ABC/"),
            dict(views=500, url="https://instagram.com/reel/ABC/", id=2),
            dict(views=500, id="2"),
            dict(views=500, shortcode="ABC"),
            dict(views=20, url="https://unknown.example/private?token=hidden"),
            dict(views=10, handle="peer", shortCode="ABC"),
        ])
        self.assertEqual([p["row"] for p in result], [1, 6, 5])
        self.assertEqual(result[-1]["url"], "")
        self.assertEqual(result[0]["handle_median"], 50)

    def test_carousel_evidence_does_not_override_explicit_video(self):
        row = dict(username="@Studio", childPosts=[{}, {}], likes=20, comments=3)
        self.assertEqual(normalize(row, 1)["type"], "carousel")
        self.assertEqual(normalize(dict(row, type="Video"), 1)["type"], "reel")
        self.assertEqual(normalize(dict(row, childPosts=[]), 1)["type"], "unknown")
        item = normalize(dict(row, type="Sidecar"), 1)
        self.assertEqual((item["type"], item["engagement"]), ("carousel", 23))
        self.assertNotIn("childPosts", item)


if __name__ == "__main__":
    unittest.main()
