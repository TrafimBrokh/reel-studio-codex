"""Face, OCR and title geometry fixtures, plus a local macOS Vision smoke test."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import face_review


class FaceReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.video = cls.root/"Test clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=216x384:d=1:r=30",
                        "-c:v", "libx264", str(cls.video)], check=True)

    def setUp(self):
        self.title = dict(id="label", track=1, at=0, duration=1, kind="text", fontSize=20,
                          text="Hello", y=.5)
        self.data = dict(version=2, width=216, height=384, clips=[self.title])
        self.face = [.3, .40, .4, .20, .94]

    def review(self, rows):
        with patch.object(face_review, "_observe", return_value=rows):
            return face_review.analyze(self.video, self.data)

    def test_title_repair_avoids_other_faces_and_burned_text(self):
        second = [.30, .65, .25, .20, .94]
        ocr = [.35, .46, .22, .08, .93, 1]
        data = self.review([[self.face, ocr], [self.face], [second]])
        self.assertEqual(data["summary"]["overlaps"], 2)
        hit, = data["issues"]
        self.assertEqual((hit["code"], hit["clipId"]), ("face_title", "label"))
        self.assertAlmostEqual(hit["end"], 2/3, places=4)
        self.assertEqual(len(hit["evidence"]["faceBoxes"]), 2)
        self.assertLess(hit["evidence"]["suggestedY"], .35)
        self.title["y"] = hit["evidence"]["suggestedY"]
        self.assertEqual(self.review([[self.face], [self.face], [second]])["issues"], [])

    def test_edge_and_ocr_without_project(self):
        face = [0, .30, .5, .45, .90]
        text = [.06, .48, .82, .09, .90, 1]
        with patch.object(face_review, "_observe", return_value=[[face, text], [], [face]]):
            report = face_review.analyze(self.video)
        self.assertEqual([x["code"] for x in report["issues"]], ["face_edge", "face_title", "face_edge"])
        self.assertEqual(report["summary"]["edgeFrames"], 2)
        self.assertNotIn("clipId", report["issues"][1])
        self.assertNotIn("suggestedY", report["issues"][1]["evidence"])

    def test_animated_and_occluded_titles(self):
        self.title.update(keyframes=[dict(t=1, y=0)])
        data = self.review([[self.face]]*3)
        self.assertEqual(data["summary"]["overlaps"], 1)
        self.assertNotIn("suggestedY", data["issues"][0]["evidence"])
        self.data["trackSettings"] = {"1": dict(hidden=True)}
        self.assertEqual(self.review([[self.face]]*3)["issues"], [])

    def test_no_safe_lane_or_low_confidence(self):
        self.assertEqual(self.review([[[0, .1, .2, .4, .3]]]*3)["issues"], [])
        full = [.1, .06, .8, .83, .91]
        hit, = self.review([[full]]*3)["issues"]
        self.assertNotIn("suggestedY", hit["evidence"])

    def test_project_alignment_and_unavailable_source(self):
        self.title["duration"] = 2
        report = self.review([[self.face]]*3)
        self.assertFalse(report["summary"]["projectAligned"])
        self.assertEqual(report["issues"], [])
        self.title["duration"] = 1
        self.data["clips"].append(dict(id="absent", kind="video", track=0,
                                       path="not available.mp4", at=0, duration=1))
        self.assertTrue(self.review([[self.face]]*3)["summary"]["projectAligned"])

    def test_long_movie_limits_sampling_and_does_not_infer_sustained_hits(self):
        with patch.object(face_review, "media_info", return_value=dict(
                kind="video", width=216, height=384, duration=1800)), patch.object(
                    face_review, "_observe", return_value=[[self.face]]*face_review.MAX_SAMPLES):
            self.title["duration"] = 1800
            report = face_review.analyze(self.video, self.data)
        self.assertEqual(report["summary"]["samples"], face_review.MAX_SAMPLES)
        self.assertLessEqual(report["issues"][0]["end"], .5)
        self.assertNotIn("suggestedY", report["issues"][0]["evidence"])

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("xcrun"), "Apple Vision")
    def test_real_vision_on_synthetic_movie(self):
        path = self.root/"Title project.json"
        path.write_text(json.dumps(self.data))
        result = face_review.analyze(self.video, path)
        self.assertEqual(result["summary"]["samples"], 3)
        self.assertEqual(result["summary"]["framesWithFaces"], 0)
        self.assertEqual(result["issues"], [])


if __name__ == "__main__":
    unittest.main()
