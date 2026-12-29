"""Offline transcript selection and editable timeline checks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import write_srt
from highlights import choose, sentences, timed_cues
from project import validate


class HighlightsTests(unittest.TestCase):
    def test_hour_to_minute(self):
        # A complete hour with repeated material and a distinct result every five minutes.
        cues = [(i*300, (i+1)*300, f"Battery test result {i}." if i % 30 == 0 else
                 "Welcome back.") for i in range(360)]
        lines = list(sentences(cues, 3600*30, 30, [], False))
        selected = choose(lines, 60*30, 30)
        self.assertEqual(sum(p.frames for p in selected), 60*30)
        starts = [p.start for p in selected]
        self.assertEqual(starts, sorted(set(starts)))
        self.assertEqual((starts[0], starts[-1]), (0, 330*300))
        self.assertTrue(all("result" in p.lines[0].text for p in selected))

    def test_keep_context_and_remove_repeats(self):
        cues = [(0, 30, "Why do panels fail?"), (35, 75, "The connectors get wet."),
                (80, 110, "The connectors get wet."), (190, 210, "The connectors do not get wet.")]
        lines = list(sentences(cues, 210, 30, [], False))
        selected = choose(lines, 180, 30)
        self.assertEqual([(p.start, p.end) for p in selected], [(0, 75), (190, 210)])

    def test_optional_context_leaves_space_for_topic(self):
        cues = [(0, 30, "The setup."), (30, 60, "This took hours."),
                (75, 120, "Battery capacity doubled.")]
        lines = list(sentences(cues, 120, 30, [], False))
        selected = choose(lines, 75, 30, topic="battery", opening="setup")
        self.assertEqual([(p.start, p.end) for p in selected], [(0, 30), (75, 120)])

    def test_constraints(self):
        cues = [(0, 30, "Наша реклама."), (33, 65, "Тест"), (66, 105, "батареи."),
                (110, 150, "Новая цена известна.")]
        lines = list(sentences(cues, 150, 30, ["реклама"], False))
        self.assertEqual(len(lines), 3)
        for kwargs in [dict(topic="тест", budget=71), dict(opening="реклама", budget=150),
                       dict(topic="нет", budget=150), dict(budget=30)]:
            with self.assertRaises(ValueError):
                choose(lines, fps=30, **kwargs)
        selected = choose(lines, 72, 30, topic="БАТАРЕИ")
        self.assertEqual(selected[0].start, 33)
        self.assertEqual(selected[0].end, 105)
        for bad in [[(0, 25, "First"), (23, 30, "Overlap")], [(0, 31, "Long")]]:
            with self.assertRaises(ValueError):
                list(sentences(bad, 30, 30, [], False))

    def test_word_json(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"word times.json"
            rows = [dict(start=0, end=.5, text="Small"), dict(start=.5, end=.5, text="steps."),
                    dict(start=.5, end=.75, text="Always.")]
            path.write_text(json.dumps(rows))
            self.assertEqual(list(timed_cues(path, 24)), [(0, 12, "Small steps."), (12, 18, "Always.")])
            rows[-1]["start"] = .1
            path.write_text(json.dumps({"segments": rows}))
            with self.assertRaises(ValueError):
                list(timed_cues(path, 24))

    def test_cli_review_captions_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            video, srt = root/"local source.mp4", root/"local source.srt"
            out, review = root/"new edit"/"project.json", root/"review.json"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=128x96:d=8",
                            "-f", "lavfi", "-i", "anullsrc=r=16000:d=8", "-c:v", "libx264",
                            "-c:a", "aac", str(video)], check=True)
            write_srt([(0, 30, "Battery"), (31, 50, "life improved."),
                       (50, 75, "Our battery sponsor."), (75, 100, "Unrelated remarks."),
                       (125, 150, "Here is the result.")], srt, 25)
            command = [sys.executable, "-B", str(S/"highlights.py"), video, srt, "--target", "3.01",
                       "--topic", "battery", "--exclude", "sponsor", "--opening", "the result",
                       "--captions", "--fps", "25", "-o", out, "--review", review]
            subprocess.run(command, capture_output=True, check=True)
            subprocess.run([sys.executable, "-B", str(S/"timeline.py"), "check", out],
                           capture_output=True, check=True)
            data = json.loads(out.read_bytes())
            self.assertEqual(data["highlightReview"], json.loads(review.read_bytes()))
            self.assertEqual(data["highlightReview"]["seconds"], 3)
            self.assertEqual(data["highlightReview"]["excluded"], 1)
            self.assertFalse(Path(data["clips"][0]["path"]).is_absolute())
            clips = validate(data, out.parent)["clips"]
            self.assertEqual([(c["offset"], c["at"]) for c in clips if c["kind"] == "video"],
                             [(5, 0), (0, 1)])
            self.assertEqual([c["at"] for c in clips if c.get("caption")], [0, 1, 2.24])
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual(json.loads(out.read_bytes()), data)
            out.unlink()
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertFalse(out.exists())
            self.assertEqual(json.loads(review.read_bytes()), data["highlightReview"])


if __name__ == "__main__":
    unittest.main()
