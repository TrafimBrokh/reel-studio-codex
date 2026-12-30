"""Per-account controls and separate views and engagement samples."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from competitor_rank import breakdown, pairs


def posts(owner, *views):
    return [dict(handle=owner, id=i, views=value) for i, value in enumerate(views, 1)]


class CompetitorMulti(unittest.TestCase):
    def test_limit_accounts_before_selecting_winners(self):
        rows = posts("a", 30, 20, 10, 5, 1) + posts("b", 9, 50, 11, 10, 7) + posts("c", 2, 1, 0)
        picks, summary = pairs(rows, "views", 2, 6, winners_per_account=2)
        self.assertEqual([(w["ownerUsername"], w["rank"], w["row"], t["row"]) for w, t in picks],
                         [("b", 1, 7, 9), ("b", 2, 8, 9), ("a", 1, 1, 3), ("a", 2, 2, 3)])
        self.assertEqual((summary["eligible_accounts"], summary["pairs"], summary["low_confidence_pairs"]),
                         (3, 4, 4))
        self.assertEqual(summary["scored"], len(rows))
        default, _ = pairs(rows, "views", 2, 6)
        self.assertEqual(default, picks[::2])

    def test_tied_winners_same_control_independent_copies(self):
        rows = posts("@Demo", 90, 90, 20, 20, 5, 3)
        rows[2]["caption"] = "One control"
        rows += [dict(handle="demo", id="2", views=900)]
        picks, summary = pairs(rows, "views", 10, 3, 7)
        self.assertEqual([(w["row"], t["row"], t["rank"]) for w, t in picks], [(1, 3, 3), (2, 3, 3)])
        self.assertEqual(summary["exclusions"], {"duplicate": 1})
        picks[0][1].pop("caption")
        self.assertEqual(picks[1][1]["caption"], "One control")
        self.assertEqual(rows[2]["caption"], "One control")
        self.assertNotIn("rank", rows[0])

    def test_even_sample_and_metric_specific_deduplication(self):
        rows = [dict(handle="A", id="a", views=80, likes=100),
                dict(handle="@a", id="a", views=1000, likes=5, comments=3),
                dict(handle="a", views=10, likes=60, comments=0),
                dict(handle="a", views=30, likes=30, comments=1),
                dict(handle="a", views=20)]
        account, = breakdown(rows, 4)
        self.assertEqual(account["ownerUsername"], "a")
        self.assertEqual(account["views"], dict(count=4, median=25, low_confidence=False, best_row=1,
                                                best=80, typical_row=5, typical=20, ratio=3.2))
        self.assertEqual(account["engagement"], dict(count=3, median=31, low_confidence=True, best_row=3,
                                                     best=60, typical_row=4, typical=31, ratio=60 / 31))
        for metric in ("views", "engagement"):
            selected, _ = pairs(rows, metric, 1, 4, 10)
            summary = account[metric]
            self.assertEqual((selected[0][0]["row"], selected[0][1]["row"]),
                             (summary["best_row"], summary["typical_row"]))
            self.assertTrue(all(w[metric] > summary["median"] >= t[metric] for w, t in selected))

    def test_missing_flat_and_zero_samples(self):
        rows = [None, dict(handle="invalid handle", views=20), dict(handle="empty", likes=30)]
        rows += posts("flat", 4, 4, 4) + posts("zero", 0, 0, 50)
        accounts = breakdown(rows, 3)
        self.assertEqual([a["ownerUsername"] for a in accounts], ["empty", "flat", "zero"])
        missing = dict(count=0, median=None, best=None, best_row=None, typical=None, typical_row=None,
                       ratio=None, low_confidence=True)
        self.assertEqual(accounts[0]["views"], missing)
        self.assertTrue(all(a["engagement"] == missing for a in accounts))
        self.assertEqual(accounts[1]["views"]["ratio"], 1)
        self.assertEqual(accounts[2]["views"]["median"], 0)
        self.assertEqual(accounts[2]["views"]["best_row"], 9)
        self.assertIsNone(accounts[2]["views"]["ratio"])
        self.assertEqual(pairs(rows, "views", 3, 3, 5)[0], [])

    def test_large_counts_do_not_collapse_to_a_tie(self):
        value = 10 ** 19
        rows = posts("a", value + 1, value, value - 1) + posts("b", value + 2, value, value - 1)
        selected, _ = pairs(rows, "views", 1, 3, 3)
        self.assertEqual([w["ownerUsername"] for w, _ in selected], ["b"])

    def test_invalid_limits(self):
        for value in (0, -1, True, 1.5, None):
            with self.assertRaises(ValueError):
                pairs([], "views", 2, 3, value)
            with self.assertRaises(ValueError):
                breakdown([], value)


if __name__ == "__main__":
    unittest.main()
