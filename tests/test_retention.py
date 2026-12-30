"""Observed audience data stays separate from editorial heuristics."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import retention


class Retention(unittest.TestCase):
    def test_fractional_export_and_plateau(self):
        text = ("relativeRetentionPerformance,elapsedVideoTimeRatio,audienceWatchRatio\n"
                "0.91,1,0.65\n0.90,0,1.00\n0.30,.3,1.255\n0.1,.4,1.255\n0.05,.8,0.90")
        result = retention.analyze(text, 20)
        self.assertEqual(result["points"][1], {"time": 6, "percent": 125.5})
        self.assertEqual([p["time"] for p in result["peaks"]], [6])
        self.assertEqual(result["summary"]["largestDrop"], 35.5)
        self.assertEqual([p["delta"] for p in result["drops"]], [35.5, 25])
        self.assertTrue(result["warnings"])

    def test_decimal_comma_percent_fields_and_bom(self):
        result = retention.analyze("\ufeffВремя (%);Удержание аудитории (%)\r\n"
                                   "0%;102,4%\r\n10,5;83,2\r\n100;0", 10)
        self.assertEqual(result["points"][1]["time"], 1.05)
        self.assertEqual(result["drops"][1]["delta"], 19.2)
        self.assertEqual(result["summary"]["lastPercent"], 0)
        self.assertFalse(result["peaks"])

    def test_quoted_decimal_and_timestamps(self):
        result = retention.analyze('time,retention\n00:20,"0,8"\n1:00:20.50,0.9\n', 5000)
        self.assertEqual(result["points"], [dict(time=20, percent=.8), dict(time=3620.5, percent=.9)])
        self.assertEqual(result["summary"]["largestDrop"], 0)
        self.assertEqual(len(result["warnings"]), 2)
        self.assertEqual(result["summary"]["coverageEnd"], 3620.5)

    def test_join_by_time_does_not_invent_observations(self):
        segments = [dict(start=i, end=i+1, attention=98, energy=30, emotion="quiet") for i in range(4)]
        result = retention.analyze("seconds\tretention_percent\n0\t100\n1\t110\n3\t71\n4\t71",
                                   4, segments=segments)
        self.assertEqual(result["drops"][0]["segmentIndexes"], [1, 2])
        self.assertEqual(result["peaks"][0]["segmentIndexes"], [1])
        self.assertEqual([s["samples"] for s in result["segments"]], [1, 1, 0, 2])
        self.assertNotIn("firstPercent", result["segments"][2])
        self.assertNotIn("attention", json.dumps(result))
        self.assertEqual(result["summary"]["samples"], 4)
        self.assertEqual(segments[0]["attention"], 98)

    def test_rank_and_bound_output(self):
        text = "time,retention\n" + "".join(f"{n},{1000-n*n}\n" for n in range(21))
        data = retention.analyze(text, 20)
        self.assertEqual(len(data["drops"]), 10)
        self.assertEqual(data["summary"]["largestDrop"], 39)
        self.assertFalse(data["warnings"])

    def test_bad_exports(self):
        for text in (None, "", "seconds,percent", "time,retention\n0,11", "time,seconds,retention\n0,0,90\n1,1,80",
                     "time,attention\n0,90\n1,40", "time,retention\n0,100\n1,",
                     "seconds,retention\n0,100\n1%,50", "time_percent,retention\n0,99\n101%,70",
                     "time_ratio,retention_ratio\n0,1\n1,80%", "time_ratio,retention_ratio\n0,1\n2,0.8",
                     "time,retention\n0,89\n0,60", "time,retention\n0,100\n0:60,50",
                     "time,retention\n0,100\n2,90,35", "time,retention\n0,100\n1,-5",
                     "time,retention\n0,100\n1,=1+2", "time,retention\n0,100\n1,NaN",
                     "time,retention\n0,99\n3,80", "time,retention\n2,80\n-1,70",
                     'time,retention\n0,99\n1,"50', "é"*(retention.MAX_BYTES//2+1)):
            with self.subTest(sample=str(text)[:50]), self.assertRaises(ValueError):
                retention.analyze(text, 2)
        with patch.object(retention, "MAX_ROWS", 2), self.assertRaises(ValueError):
            retention.analyze("time,retention\n0,1\n1,2\n2,3", 5)

    def test_invalid_film_report(self):
        text = "time,retention\n0,100\n1,90"
        for duration in (None, False, True, 0, -3, float("inf"), "100", float("nan")):
            with self.assertRaises(ValueError):
                retention.analyze(text, duration)
        for segments in ([], 1, [None], [dict(start=1, end=2)], [dict(start=0, end=1)]*2,
                         [dict(start=0, end=False)], [dict(start=0, end=0)]):
            with self.assertRaises(ValueError):
                retention.analyze(text, 1, segments=segments)

    def test_cli_report_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            data, film, out = (Path(root)/name for name in ("data.csv", "film.json", "private/result.json"))
            data.write_text("seconds,retention_percent\n0,100\n8,60")
            film.write_text(json.dumps(dict(duration=8, segments=[dict(start=0, end=8)])))
            command = [str(data), "--director", str(film), "--out", str(out)]
            retention.main(command)
            self.assertEqual(out.stat().st_mode & 0o077, 0)
            report = json.loads(out.read_bytes())
            self.assertEqual(report["segments"][0]["samples"], 2)
            data.write_text("seconds,retention_percent\n0,88\n8,1")
            with patch("sys.stderr", new=io.StringIO()), self.assertRaises(SystemExit):
                retention.main(command)
            self.assertEqual(json.loads(out.read_bytes()), report)

    def test_youtube_offline_video_selection(self):
        rows = [dict(elapsedVideoTimeRatio=0.1, audienceWatchRatio=1.3, relativeRetentionPerformance=.4),
                dict(elapsedVideoTimeRatio=1, audienceWatchRatio=.65)]
        videos = [dict(videoId="first", analytics=dict(retention=[])),
                  dict(videoId="second", title="private", analytics=dict(retention=rows))]
        with tempfile.TemporaryDirectory() as root:
            data = Path(root)/"analytics.json"
            data.write_text(json.dumps(dict(videos=videos)))
            cmd = [str(data), "--duration", "10", "--video-id"]
            with patch("sys.stdout", new=io.StringIO()) as stdout:
                retention.main(cmd+["second"])
            self.assertNotIn("private", stdout.getvalue())
            self.assertEqual(json.loads(stdout.getvalue())["summary"]["firstPercent"], 130)
            for key in ("first", "missing", "second"):
                rows[1]["audienceWatchRatio"] = None
                data.write_text(json.dumps(dict(videos=videos)))
                with patch("sys.stderr", new=io.StringIO()), self.assertRaises(SystemExit):
                    retention.main(cmd+[key])


if __name__ == "__main__":
    unittest.main()
