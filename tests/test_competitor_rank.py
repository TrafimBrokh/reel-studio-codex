import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from competitor_rank import pairs


def posts(owner, *views):
    return [dict(handle=owner, views=n, id=str(i)) for i, n in enumerate(views)]


class CompetitorRank(unittest.TestCase):
    def test_relative_rank_and_same_owner_baseline(self):
        rows = posts("large", 5000, 1000, 1000, 500, 3000) + posts("small", 15, 80, 10, 5)
        picks, summary = pairs(rows, "views", 10, 4)
        self.assertEqual([(a["ownerUsername"], a["breakout"], b["row"]) for a, b in picks],
                         [("small", 6.4, 8), ("large", 5, 2)])
        for standout, typical in picks:
            self.assertEqual(standout["ownerUsername"], typical["ownerUsername"])
            self.assertNotEqual(standout["row"], typical["row"])
            self.assertFalse(standout["low_confidence"])
        self.assertEqual(summary["low_confidence_pairs"], 0)
        limited, summary = pairs(rows, "views", 1, 4)
        self.assertEqual(limited, picks[:1])
        self.assertEqual((summary["eligible_accounts"], summary["pairs"]), (2, 1))

    def test_top_uses_unrounded_ratios(self):
        rows = posts("first", 15001, 10000, 5000) + posts("second", 15002, 10000, 5000)
        picks, _ = pairs(rows, "views", 1, 3)
        self.assertEqual(picks[0][0]["ownerUsername"], "second")

    def test_exclusions_and_confidence_after_deduplication(self):
        url = "https://www.instagram.com/reel/demo"
        rows = [
            dict(handle="@Demo", views="90", url=url + "/?ref=x"),
            dict(handle="demo", views=900, url=url + "#copy"),
            dict(handle="demo", views=10, id="a"),
            dict(handle="demo", views=999, id="a"),
            dict(views=20), dict(handle="demo", views="3K"),
        ] + posts("zero", 0, 0, 20) + posts("flat", 4, 4, 4)
        picks, summary = pairs(rows, "views", 5, 3)
        self.assertEqual(summary["exclusions"], {
            "duplicate": 2, "missing or invalid handle": 1, "missing or invalid metric": 1,
            "zero account median": 3, "no above-median post": 3,
        })
        self.assertEqual((summary["rows"], summary["scored"], summary["accounts"]), (12, 2, 3))
        self.assertEqual(summary["low_confidence_pairs"], 1)
        (standout, typical), = picks
        self.assertEqual((standout["row"], typical["row"], standout["handle_median"]), (1, 3, 50))
        self.assertTrue(standout["low_confidence"] and typical["low_confidence"])

    def test_missing_comments_do_not_count_as_zero(self):
        rows = [dict(username="demo", likes=30, comments=0), dict(username="demo", likes=10, comments=40),
                dict(username="demo", likes=100)]
        picks, summary = pairs(rows, "engagement", 1, 3)
        self.assertEqual(picks[0][0]["engagement"], 50)
        self.assertEqual(summary["scored"], 2)
        picks, _ = pairs(rows, "likesCount", 1, 3)
        self.assertEqual(picks[0][0]["likesCount"], 100)

    def test_no_comparable_posts(self):
        for rows in ([], posts("only", 5), posts("zero", 0, 0)):
            picks, summary = pairs(rows, "views", 5, 3)
            self.assertEqual(picks, [])
            self.assertEqual(summary["scored"], 0)
            self.assertEqual(sum(summary["exclusions"].values()), len(rows))


if __name__ == "__main__":
    unittest.main()
