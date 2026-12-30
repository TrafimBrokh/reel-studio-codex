"""Exercise opening decisions with actual static media and simulated framing results."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import talking_head_plan
from project import portable, validate


class AdaptiveOpenIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="opening test ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.speaker = cls.root / "base shot.mp4"
        cls.cutaway = cls.root / "insert.mp4"
        for path, color, seconds in ((cls.speaker, "gray", 8), (cls.cutaway, "blue", 3)):
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                f"color={color}:s=180x320:r=25:d={seconds},drawbox=x=45:y=130:w=90:h=60:c=white:t=fill",
                "-f", "lavfi", "-i", f"anullsrc=r=16000:cl=mono:d={seconds}",
                "-threads", "1", "-c:v", "libx264", "-c:a", "aac", path,
            ], check=True)

    def setUp(self):
        base = dict(id="host", path=self.speaker.name, kind="video", fit="cover",
                    track=0, at=0, duration=8, volume=1)
        self.project = validate(dict(version=2, width=180, height=320, fps=25, clips=[base]), self.root)
        self.scene = dict(id="shot", path=str(self.cutaway), start=0, end=3, at=1.5, labels=["ocean"])
        # Nineteen words in eight seconds. The possible insert lands on frame 84.
        text = ("First heat some water then slowly pour fresh coffee into your cup "
                "and wait until the bubbles have settled.")
        self.words = [dict(start=.42*i, end=.42*i+.36, text=t) for i, t in enumerate(text.split())]
        self.report = {}

    def plan(self, framing, *, faces=True):
        before = copy.deepcopy(self.project)
        with patch("adaptive_open_framing.check", return_value=framing) as check:
            inserts = talking_head_plan.plan(self.project, self.words, [self.scene], self.report,
                                             adaptive=True, faces=faces)
            if not faces:
                check.assert_not_called()
        self.assertEqual(self.project, before)
        return inserts

    def test_clear_static_opening_survives_portable_project_round_trip(self):
        self.assertEqual(self.plan("clear"), [])
        self.assertTrue(talking_head_plan.apply_opening(self.project, self.report))
        saved = json.dumps(portable(self.project, self.root), allow_nan=False)
        clip, = validate(json.loads(saved), self.root)["clips"]
        self.assertEqual((clip["path"], clip["at"], clip["duration"], clip["volume"]),
                         (str(self.speaker), 0, 8, 1))
        keys = clip["keyframes"]
        self.assertTrue(any(k.get("scale", 1) > 1 for k in keys))
        self.assertEqual((keys[0]["scale"], keys[-1]["scale"]), (1, 1))
        self.assertGreaterEqual(keys[0]["t"], 3)
        self.assertLessEqual(keys[-1]["t"], 5)

    def test_uncertain_or_disabled_framing_keeps_the_original(self):
        before = copy.deepcopy(self.project)
        for faces, result in ((True, "unknown"), (False, "clear")):
            with self.subTest(faces=faces):
                self.report = {}
                self.assertEqual(self.plan(result, faces=faces), [])
                self.assertFalse(talking_head_plan.apply_opening(self.project, self.report))
                self.assertEqual(self.project, before)

    def test_matched_insert_prevents_a_competing_zoom(self):
        self.scene["labels"] = ["coffee"]
        insert, = self.plan("clear")
        self.assertFalse(talking_head_plan.apply_opening(self.project, self.report))
        self.project["clips"].append(insert)
        host, overlay = validate(self.project, self.root)["clips"]
        self.assertEqual(host["keyframes"], [])
        self.assertEqual((overlay["at"], overlay["path"], overlay["volume"]),
                         (84/25, str(self.cutaway), 0))


if __name__ == "__main__":
    unittest.main()
