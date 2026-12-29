"""Generate local recordings with different levels and verify the chosen cut."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from captions import write_srt
from project import validate
from takes import score, similarity, words


class TakesTests(unittest.TestCase):
    def test_conservative_matching(self):
        same = words("Это очень хороший день!")
        self.assertEqual(similarity(same, words("это очень хороший день.")), 1)
        self.assertGreater(similarity(same, words("Это очень хороший день сегодня")), .82)
        self.assertEqual(similarity(words("We sold 123 items today"), words("We sold 124 items today")), 0)
        self.assertEqual(similarity(same, words("Это не очень хороший день")), 0)

    def test_clipping_silence_and_filler_penalties(self):
        clean = [(-19, 0)]*40
        def quality(blocks, text="Here we go"):
            return score(blocks, -70, 0, 30, text)[1]
        self.assertGreater(quality(clean), quality([(-19, .1)]*40))
        self.assertGreater(quality(clean), quality(clean[:20]+[(-80, 0)]*20))
        self.assertGreater(quality(clean), quality(clean, "Um here we go"))

    def test_duplicate_and_alternate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            main, other = root/"long take.mp4", root/"other.mp4"
            # The first and last primary lines have low levels. Middle take is clear.
            for path, level in [(main, "if(between(t,1.4,2.4),1,0.008)"), (other, "1")]:
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=128x96:d=4",
                                "-f", "lavfi", "-i", "anoisesrc=r=16000:d=4:a=0.25:seed=28",
                                "-af", f"volume='{level}':eval=frame", "-c:v", "libx264",
                                "-c:a", "aac", str(path)], check=True)
            script = [(3, 33, "Let's try this again."), (45, 59, "Let's try"),
                      (59, 72, "this again."), (85, 111, "Final sentence.")]
            write_srt(script, main.with_suffix(".srt"))
            write_srt([(0, 30, "Unrelated sentence."), (32, 63, "Final sentence.")],
                      other.with_suffix(".srt"))
            out = root/"first edit"/"project.json"
            cmd = [sys.executable, "-B", str(S/"takes.py"), main, main.with_suffix(".srt"),
                   "--alternate", other, other.with_suffix(".srt"), "--captions", "--pad", "0",
                   "-o", out]
            subprocess.run(cmd, check=True, capture_output=True)
            data = json.loads(out.read_text())
            selections = [g["candidates"] for g in data["takeReview"]]
            self.assertEqual([len(g) for g in selections], [2, 2])
            self.assertTrue(all(g[1]["selected"] for g in selections))
            clips = validate(data, out.parent)["clips"]
            videos = [c for c in clips if c["kind"] == "video"]
            self.assertEqual([Path(c["path"]).name for c in videos], [main.name, other.name])
            self.assertEqual([c["at"] for c in videos], [0, .9])
            self.assertEqual([c["offset"] for c in videos], [1.5, 32/30])
            self.assertEqual([c["at"] for c in clips if c.get("caption")], [0, 14/30, .9])
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
