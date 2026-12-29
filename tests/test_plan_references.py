"""Use synthetic offline snapshots only. No account or media lookups."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import content_plan


def ig(code):
    return f"https://www.instagram.com/reel/{code}/"


def rows(handle, size, counts, tag="coffee"):
    return [{"url": ig(handle + str(i)), "handle": handle, "followers": size, "views": views,
             "caption": "PRIVATE #" + tag} for i, views in enumerate(counts)]


def rec(code, *topics, **fields):
    item = dict(handle="creator", topics=list(topics), url=ig(code), metric="views", value=100,
                handle_median=25, baseline_count=4, low_confidence=False, caption="PRIVATE")
    item.update(fields)
    return item


class Examples(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def generate(self, recommendations=None, peers=None, page=None, extra=()):
        args = ["--niche", "Coffee"]
        if page:
            src = self.root / "page.txt"
            src.write_text(page)
            args = ["--page", str(src)]
        for arg, data in [("trends", {"recommendations": recommendations} if recommendations is not None else None),
                          ("peers", peers)]:
            if data is not None:
                path = self.root / (arg + ".json")
                path.write_text(json.dumps(data))
                args += ["--" + arg, str(path)]
        folder = self.root / "draft week"
        with patch("content_plan.fetch", side_effect=AssertionError), redirect_stdout(io.StringIO()):
            content_plan.main([*args, *extra, "--out", str(folder)])
        text = (folder / "plan.json").read_text()
        self.assertNotIn("PRIVATE", text)
        return json.loads(text)["days"]

    def test_week_and_peer_medians(self):
        data = sum((rows(f"maker{i}", 1000, [10, 20, 30, 200 + i]) for i in range(7)), [])
        data += rows("large", 2001, [1, 1, 1, 900])
        data += rows("small", 499, [1, 1, 1, 999])
        data += rows("prolific", 1050, [400] * 100)
        data += rows("other", 1000, [500] * 20, "camera")
        data += rows("tiny", 1000, [900] * 2)
        days = self.generate(peers={"posts": data + data}, extra=["--followers", "1000"])
        self.assertEqual(len({d["inspiration"]["url"] for d in days}), 7)
        self.assertEqual(days[0]["inspiration"]["url"], ig("maker63"))
        for day in days:
            self.assertEqual(day["reference_status"], "above_median")
            self.assertEqual(day["performance"]["median"], 20)
            self.assertEqual(day["peers"]["count"], 7)
            self.assertEqual(day["peers"]["median"], 25)
            self.assertEqual(day["peers"]["lift"], day["performance"]["value"] / 25)

    def test_only_measured_and_verified_shapes(self):
        link = "https://www.tiktok.com/@creator/video/123456"
        data = [rec("ok", "coffee", url=link), rec("wrong", "coffee", url=link.replace("creator", "other")),
                rec("bad", "coffee", value=25), rec("invalid", "coffee", value=True),
                rec("small", "coffee", baseline_count=2), rec("zero", "coffee", handle_median=0),
                rec("token", "coffee", url=ig("code") + "?token=private"), rec("weak", "coffee", low_confidence=True),
                rec("other", "camera"), {"url": ig("legacy"), "low_confidence": False, "topics": ["coffee"]}]
        days = self.generate(data)
        self.assertEqual(days[0]["inspiration"]["url"], link)
        self.assertNotIn("peers", days[0])
        self.assertEqual(days[1]["reference_status"], "unverified")
        self.assertTrue(all(d["reference_status"] == "missing" for d in days[2:]))

    def test_competing_links_for_two_topics(self):
        page = "Demo\nCamera mount\nTripod legs\nA coffee grinder\nAnother example\nOther uses\nSupport available\nLast note"
        days = self.generate([rec("both", "tripod", "camera"), rec("alone", "camera", value=50)], page=page)
        self.assertEqual(days[0]["inspiration"]["url"], ig("alone"))
        self.assertEqual(days[1]["inspiration"]["url"], ig("both"))

    def test_no_peer_claim_with_insufficient_other_accounts(self):
        data = rows("maker", 1000, [1, 2, 3, 5]) + rows("owner", 1000, [20] * 4)
        data += rows("second", 1000, [25] * 4) + rows("large", 3000, [55] * 4)
        result = self.generate(peers=data)
        self.assertIn("performance", result[0])
        self.assertNotIn("peers", result[0])

    def test_require_coherent_sizes(self):
        for data, extra in [(None, ["--followers", "55"]),
                            (rows("a", 100, [10]) + rows("a", 200, [5, 6]), [])]:
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.generate(peers=data, extra=extra)
