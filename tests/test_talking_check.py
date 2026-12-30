"""Talking-head opening checks with synthetic pictures and offline face observations."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import talking_check
import talking_vision


FACE = dict(x=.3, y=.2, w=.4, h=.4, confidence=.9)


def frames(cuts=(), count=32):
    return [dict(time_s=i / 4, cut_candidate=i / 4 in cuts) for i in range(count)]


def centered(count=32):
    return [dict(faces=[FACE.copy()]) for _ in range(count)]


class TalkingCheck(unittest.TestCase):
    def test_pace_depends_on_style(self):
        for cuts, hold, preferred in [([], 8, "intimate"), (list(range(1, 8)), 1, "rapid")]:
            for style in ("rapid", "intimate"):
                with self.subTest(cuts=cuts, style=style):
                    report = talking_check.assess(frames(cuts), centered(), 8, style)
                    self.assertEqual(report["style"], style)
                    self.assertEqual(report["visibility"]["visible_samples"], 32)
                    self.assertEqual(report["visibility"]["status"], "ok")
                    pace = report["pace"]
                    self.assertEqual(pace["cut_candidates_s"], cuts)
                    self.assertEqual(pace["longest_hold_s"], hold)
                    self.assertEqual(pace["status"], "ok" if style == preferred else "review")
                    self.assertEqual(report["status"], pace["status"])

    def test_missing_face_and_poor_framing_prompt_review(self):
        for face in (None, dict(FACE, x=.01), dict(FACE, w=.08, h=.08)):
            with self.subTest(face=face):
                rows = centered()
                rows[0] = dict(faces=[] if face is None else [face])
                report = talking_check.assess(frames(), rows, 8, "intimate")
                self.assertEqual(report["status"], "review")
                self.assertEqual(report["visibility"]["status"], "review")
                self.assertEqual(report["visibility"]["unknown_samples"], 0)
        report = talking_check.assess(frames(), [dict(faces=[]) for _ in range(32)], 8, "intimate")
        self.assertEqual(report["visibility"]["missing_samples"], 32)
        self.assertEqual(report["status"], "review")

    def test_exact_two_percent_margins_are_symmetric(self):
        rows = centered()
        for i, x in enumerate((.02, .68)):
            rows[i]["faces"][0].update(x=x, w=.3)
        report = talking_check.assess(frames(), rows, 8, "intimate")
        self.assertEqual(report["visibility"]["status"], "ok")

    def test_opening_coverage_and_late_cutaways(self):
        # Nine of the first twelve observations suffice if the first face is visible.
        for missing, rapid, intimate in [(range(1, 4), "ok", "ok"),
                                         (range(1, 5), "review", "review"),
                                         (range(12, 19), "ok", "review")]:
            rows = centered()
            for index in missing:
                rows[index] = dict(faces=[])
            for style, expected in (("rapid", rapid), ("intimate", intimate)):
                with self.subTest(missing=missing, style=style):
                    report = talking_check.assess(frames(), rows, 8, style)
                    self.assertEqual(report["visibility"]["status"], expected)

    def test_flash_and_incomplete_picture_do_not_establish_pace(self):
        for grid in (frames([1, 1.25]), frames()[1:], frames()[:-1]):
            with self.subTest(first=grid[0], last=grid[-1]):
                report = talking_check.assess(grid, centered(len(grid)), 8, "intimate")
                self.assertEqual(report["pace"]["status"], "unknown")
                self.assertEqual(report["status"], "unknown")
        # The final sample at 2.00 s represents only the remaining 100 ms.
        report = talking_check.assess(frames([1], count=9), centered(9), 2.1, "rapid")
        self.assertAlmostEqual(report["pace"]["longest_hold_s"], 1.1)

    def test_uncertain_sample_preserves_unknown_and_omits_raw_data(self):
        for row in [dict(error="no detector", faces=[]), dict(faces=[dict(FACE, confidence=.1)]),
                    dict(faces=[dict(FACE, x=.05), dict(FACE, x=.55)]),
                    dict(faces=[dict(FACE, x=.9)]), dict(faces=[dict(FACE, w=float("nan"))])]:
            with self.subTest(row=row):
                rows = centered()
                rows[12] = row
                report = talking_check.assess(frames(), rows, 8, "intimate")
                visibility = report["visibility"]
                self.assertEqual(visibility["status"], "unknown")
                self.assertEqual(visibility["visible_samples"], 31)
                self.assertEqual(visibility["unknown_samples"], 1)
                self.assertEqual(visibility["missing_samples"], 0)
                self.assertEqual(report["status"], "unknown")
                payload = json.dumps(report, allow_nan=False)
                self.assertNotIn("no detector", payload)
                self.assertNotIn('"confidence"', payload)

    def test_short_picture_and_invalid_inputs(self):
        report = talking_check.assess(frames(count=2), centered(2), .5, "intimate")
        self.assertEqual(report["status"], "unknown")
        for observations, style in [(centered(31), "rapid"), (centered(), "typo")]:
            with self.assertRaises(ValueError):
                talking_check.assess(frames(), observations, 8, style)
        grid = frames()
        del grid[10]
        with self.assertRaises(ValueError):
            talking_check.assess(grid, centered(31), 8, "intimate")


class VisionBatch(unittest.TestCase):
    paths = [Path("a.jpg"), Path("b.jpg")]

    def assert_unavailable(self, results):
        self.assertEqual(len(results), len(self.paths))
        for row in results:
            self.assertTrue(row["error"])
            self.assertEqual(row["faces"], [])

    def test_no_vision_preserves_one_explicit_error_per_sample(self):
        with patch.object(sys, "platform", "linux"), patch.object(subprocess, "run") as run:
            results = talking_vision.detect_faces(self.paths)
        run.assert_not_called()
        self.assert_unavailable(results)

    def test_vision_rows_keep_order_and_distinguish_empty_frames_from_errors(self):
        rows = [dict(faces=[]), dict(faces=[FACE]), dict(faces=[], error="unreadable")]
        result = subprocess.CompletedProcess([], 0, stdout=json.dumps(rows).encode())
        with patch.object(sys, "platform", "darwin"), patch.object(subprocess, "run", return_value=result):
            self.assertEqual(talking_vision.detect_faces(self.paths + [Path("c.jpg")]), rows)

    def test_corrupt_or_interrupted_worker_cannot_confirm_visibility(self):
        invalid = [dict(faces=[]), dict(faces=[dict(FACE, y=.9)])]
        for response in [b"bad json", b'[{"faces":[]}]', json.dumps(invalid).encode(),
                         subprocess.TimeoutExpired("worker", 90), OSError("no worker")]:
            result = (response if isinstance(response, Exception)
                      else subprocess.CompletedProcess([], 0, stdout=response))
            with self.subTest(response=response), patch.object(sys, "platform", "darwin"), \
                    patch.object(subprocess, "run", side_effect=[result]):
                self.assert_unavailable(talking_vision.detect_faces(self.paths))


class TalkingMovie(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.movie = Path(temp.name) / "ten seconds.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=black:s=96x160:r=8:d=10,drawbox=color=white:t=fill:enable='lt(mod(t,2),1)'",
                        "-c:v", "libx264", str(cls.movie)], check=True, timeout=30)

    def test_cli_measures_first_eight_seconds_and_preserves_existing_report(self):
        out = self.movie.with_name("review.json")
        argv = ["talking_check.py", str(self.movie), "--style", "rapid", "--out", str(out)]

        def detect(paths):
            self.assertTrue(all(path.is_file() for path in paths))
            return centered(len(paths))

        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()), redirect_stderr(StringIO()), \
                patch.object(talking_check, "detect_faces", side_effect=detect) as detector:
            talking_check.main()
            detector.assert_called_once()
            pictures = detector.call_args.args[0]
            self.assertEqual(len(pictures), 32)
            self.assertFalse(any(path.exists() for path in pictures))
            self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["pace"]["cut_candidates_s"], list(range(1, 8)))
            self.assertEqual(report["status"], "ok")
            self.assertNotIn(str(self.movie), json.dumps(report))
            out.write_bytes(b"keep")
            with self.assertRaises(SystemExit) as exc:
                talking_check.main()
            self.assertNotEqual(exc.exception.code, 0)
            self.assertEqual(out.read_bytes(), b"keep")

    def test_unavailable_or_incomplete_detector_preserves_pace_measurement(self):
        for failure in (OSError("unavailable"), centered(31)):
            with self.subTest(failure=type(failure)), \
                    patch.object(talking_check, "detect_faces", side_effect=[failure]):
                report = talking_check.analyze(self.movie, "rapid")
                self.assertEqual(report["status"], "unknown")
                self.assertEqual(report["visibility"]["unknown_samples"], 32)
                self.assertEqual(report["pace"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
