import tempfile
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import creator_results as scores


class CreatorResults(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "posts.csv"
        self.header = "post,topic,hook,views,retention3\n"
        self.data = "1,Вода,Покажи озеро,120,44\n2,Горы,Смотри выше,480,22\n3,Вода,Волны,100,81\n"

    def save(self, data=None):
        self.file.write_text(self.header + (self.data if data is None else data))
        return scores.remember(self.root, "A", "instagram", self.file, "Week 1")

    def test_outliers_and_similarity_are_different(self):
        first = self.save()
        self.assertFalse(self.save()["added"])
        self.file.unlink()
        r = scores.compare(self.root, "A", "instagram", "вода", proposed="Покажи озеро")
        self.assertEqual(r["matches"][0]["hookOverlap"], 1)
        self.assertEqual(r["leaders"][0]["relativeToMedian"], 4)
        self.assertEqual(r["median"], 120)
        self.assertEqual(r["snapshot"], first["id"])
        retained = scores.compare(self.root, "A", "instagram", "Вода", metric="retention3")
        self.assertEqual(retained["leaders"][0]["post"], "3")
        for channel, platform in [("A", "youtube"), ("B", "instagram")]:
            self.assertEqual(scores.compare(self.root, channel, platform, "вода")["status"], "no_history")
            with self.assertRaises(ValueError):
                scores.compare(self.root, channel, platform, "вода", snapshot=first["id"])

    def test_small_sample_and_zero_median(self):
        initial = self.save("1,Boat,Sail,1,\n")
        self.assertFalse(scores.compare(self.root, "A", "instagram", "boat")["leaders"])
        self.save("2,Boat,Sail,0,\n3,Boat,Sail,0,\n4,Boat,Sail,42,\n")
        self.assertEqual(scores.compare(self.root, "A", "instagram", "boat")["status"], "zero_median")
        r = scores.compare(self.root, "A", "instagram", "boat", snapshot=initial["id"])
        self.assertEqual(r["status"], "small_sample")

    def test_bad_metrics_and_duplicate_ids(self):
        for raw in [self.data * 2, "1,t,a,-50,0", "1,t,a,8,nan", "1,t,a,8,105"]:
            with self.assertRaises(ValueError):
                self.save(raw)
