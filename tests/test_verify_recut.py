"""Exercise an approved title move against real, silent before and after exports."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import film_review
import recut_plan
import review_loop
import timeline
import verify_recut


def prepare_cut(root):
    scene = root / "scene.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x240:r=24:d=2",
                    "-an", "-c:v", "libx264", "-threads", "1", str(scene)], check=True)
    data = dict(version=2, width=160, height=240, fps=24, clips=[
        dict(id="main", kind="video", path=scene.name, track=0, at=0, duration=2),
        dict(id="title", kind="text", track=1, text="Test", fontSize=18,
             x=.5, y=.01, at=0, duration=1)])
    project = root / "project.json"
    project.write_text(json.dumps(data))
    video = timeline.render(data, root, root / "export")
    report = film_review.review(video, root / "review", project=project, faces=False)
    form = review_loop.template()
    form["notes"].append(dict(id="read", category="legibility", priority="high", start=0, end=1,
                              issue="The title may be too brief.", action="Check reading time."))
    verdict = review_loop.record(report, root, manual=form, cut="title-test")
    clipped, = [row["id"] for row in verdict["fixes"] if row["code"] == "title_clipped"]
    manual, = [row["id"] for row in verdict["fixes"] if row["source"] == "manual"]
    edits = root / "edits.json"
    edits.write_text(json.dumps([dict(fix=clipped, clip="title", op="y", value=.5)]))
    preview = recut_plan.cli(["preview", str(project), str(root / "verdict.json"), str(edits),
                              "--clip", "title", "--out", str(root / "plan")])
    return preview, clipped, manual


class VerifyRecut(unittest.TestCase):
    def test_measured_title_fix_preserves_manual_review_and_original(self):
        with tempfile.TemporaryDirectory(prefix="verify recut ") as folder:
            root = Path(folder).resolve()
            preview, clipped, manual = prepare_cut(root)
            self.assertEqual(preview["status"], "awaiting_approval")
            original = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            out = root / "revised"
            result = verify_recut.cli([str(root / "project.json"), str(root / "verdict.json"),
                                       preview["preview"], "--approved-plan", preview["plan"],
                                       "--out", str(out)])
            self.assertEqual(result["status"], "needs_review")
            for key in ("project", "video", "verification", "verdict", "sheet"):
                self.assertTrue(Path(result[key]).is_file(), key)
            new_video = out / "export/export.mp4"
            self.assertEqual(Path(result["video"]), new_video)
            self.assertNotEqual(new_video.read_bytes(), original[root / "export/export.mp4"])
            revised = json.loads((out / "project.json").read_text())
            self.assertEqual(revised["clips"][1]["y"], .5)
            self.assertEqual((out / revised["clips"][0]["path"]).resolve(), root / "scene.mp4")
            report = json.loads((out / "review/review.json").read_text())
            self.assertGreater(report["quality"]["samples"], 0)
            self.assertNotIn("title_clipped", {i["code"] for i in report["quality"]["issues"]})
            verification = json.loads((out / "verification.json").read_text())
            self.assertEqual(verification["exportSha256"], sha256(new_video.read_bytes()).hexdigest())
            self.assertEqual(verification["samples"], report["quality"]["samples"])
            checks = {row["id"]: row for row in verification["issues"]}
            self.assertTrue(checks[clipped]["targeted"])
            self.assertEqual(checks[clipped]["status"], "verified")
            proof = checks[clipped]["evidence"]
            self.assertEqual(proof["code"], "title_clipped")
            self.assertLess(proof["before"][1], 0)
            self.assertGreaterEqual(proof["after"][1], proof["safe"][1])
            self.assertFalse(checks[manual]["targeted"])
            self.assertEqual(checks[manual]["status"], "needs_review")
            self.assertIsNone(checks[manual]["evidence"])
            verdict = json.loads((out / "verdict.json").read_text())
            self.assertEqual(verdict["changes"]["verified"], [clipped])
            self.assertIn(manual, verdict["changes"]["unconfirmed"])
            self.assertEqual(verdict["verificationHistory"], [preview["plan"]])
            for path, content in original.items():
                self.assertEqual(path.read_bytes(), content, path.name)


if __name__ == "__main__":
    unittest.main()
