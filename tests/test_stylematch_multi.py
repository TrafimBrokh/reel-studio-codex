"""Offline tests for weighted reference matching, using generated frames and noise."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from project import validate
from stylematch import ATTRIBUTES, blend, levels, measure, scan, titles, weights_for


def options(**values):
    args = dict(weights=None, **{key+"_weights": None for key in ATTRIBUTES})
    args.update(values)
    return argparse.Namespace(**args)


def profile(edges, warmth, y, color, audio):
    style = dict(textBox=[.5, y, .04], textRGB=color)
    shots = [dict(startFrame=a, frames=b-a, warmth=warmth, saturation=50, **style)
             for a, b in zip(edges, edges[1:])]
    return dict(frames=edges[-1], shots=shots, cues=[style], audio=audio)


class MultipleReferences(unittest.TestCase):
    def test_blending_at_relative_times(self):
        a = profile([0, 15, 60], 30, .2, [255, 255, 255], [-40, -30, -20, -10])
        b = profile([0, 20, 30], -30, .6, [255, 255, 0], [-10, -20])
        weights = weights_for(options(weights="1,3", text_weights="1,1", audio_weights="0,1"), 2)
        data = blend([a, b], weights, 30)
        self.assertEqual([s["frames"] for s in data["shots"]], [34, 26])
        self.assertEqual(data["shots"][0]["warmth"], -15)
        self.assertEqual(data["audioDbHalfSeconds"], [-10, -12.5, -17.5, -20])
        style = data["captionStyles"][0]
        self.assertEqual(style["textBox"], [.5, .4, .04])
        self.assertEqual(style["textRGB"], [255, 255, 128])
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp)/"copy.srt"
            srt.write_text("1\n00:00:00,500 --> 00:00:01,000\nMy text\n")
            caption = next(titles(srt, data["shots"], 1080, 1920, styles=[style]))
            self.assertEqual((caption["y"], caption["color"], caption["text"]), (.4, "#FFFF80", "My text"))

    def test_different_counts_missing_measurements_and_rounding(self):
        a = profile([0, 1, 2, 4], 20, .4, [255]*3, [])
        b = profile([0, 8], 10, .8, [255]*3, [-20])
        a["cues"] = [{}]
        data = blend([a, b], weights_for(options(), 2), 30)
        self.assertEqual([s["frames"] for s in data["shots"]], [2, 2])
        self.assertEqual(data["audioDbHalfSeconds"], [-20])
        self.assertEqual(data["captionStyles"][0]["textBox"][1], .8)
        b["shots"] = [dict(b["shots"][0], startFrame=i, frames=1) for i in range(8)]
        data = blend([a, b], weights_for(options(weights="0,1", audio_weights="1,0"), 2), 30)
        self.assertEqual([s["frames"] for s in data["shots"]], [1]*4)
        self.assertEqual(data["audioDbHalfSeconds"], [])

    def test_invalid_weights(self):
        for value in ("1", "1,2,3", "0,0", "-1,2", "1,nan", "inf,1", "1,,", "0,"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "color-weights"):
                weights_for(options(color_weights=value), 2)

    def test_cue_outside_shot_midpoint_gets_its_own_text_measurement(self):
        def sample(src, info, a, b, path):
            Image.new("RGB", (96, 128), "yellow").save(path)
            return (a+b)/2

        with tempfile.TemporaryDirectory() as tmp, patch("stylematch.cuts", return_value=[]), \
                patch("stylematch.grab", side_effect=sample) as grab:
            samples = {}
            data = measure("video", dict(duration=4, audio=False), 7, Path(tmp), 30,
                           [(.1, .2), (.4, .6)], samples)
            self.assertEqual(grab.call_count, 2)
            self.assertEqual(grab.call_args.args[2:4], (.4, .8))
            with patch("stylematch.text_zones", return_value=[[], [.5, .3, .04, .6]]):
                scan(samples, [])
            self.assertEqual(data["cues"][1], {})
            self.assertEqual(data["cues"][0]["textBox"], [.5, .3, .04])
            self.assertLess(data["cues"][0]["textRGB"][2], 5)

    def test_six_references_rapid_cut_and_independent_weights(self):
        with tempfile.TemporaryDirectory(prefix="edit ") as tmp:
            root = Path(tmp)
            sources = ["color=red:s=96x128:r=24:d=1",
                       "color=black:s=96x128:r=24:d=0.125[a];color=white:s=96x128:r=24:d=0.875[b];"
                       "[a][b]concat=n=2:v=1:a=0",
                       "color=blue:s=96x128:r=24:d=1.5", "color=yellow:s=96x128:r=24:d=1",
                       "color=gray:s=96x128:r=24:d=1", "color=green:s=96x128:r=24:d=2"]
            refs = [f"ref {i}.mp4" for i in range(6)]
            ff = ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i"]
            for i, src in enumerate(sources):
                sound = ["-f", "lavfi", "-i", "anoisesrc=d=2:seed=3:r=48000,"
                         "volume='if(lt(t,1),0.05,1)':eval=frame"] if i == 5 else []
                subprocess.run(ff+[src]+sound+["-c:v", "libx264", "-threads", "1", refs[i]],
                               cwd=root, check=True)
            subprocess.run(ff+["anoisesrc=d=1:seed=9:r=48000", "my bed.wav"], cwd=root, check=True)
            Image.new("RGB", (96, 128), "gray").save(root/"mine.png")
            extra = [part for ref in refs[1:] for part in ("--ref", ref)]
            cmd = [sys.executable, "-B", str(S/"stylematch.py"), refs[0], "mine.png", *extra,
                   "--weights", "1,1,1,1,1,1", "--pacing-weights", "0,1,0,0,0,0",
                   "--color-weights", "0,0,1,0,0,0", "--audio-weights", "0,0,0,0,0,1",
                   "--bed", "my bed.wav", "--fps", "24", "--out", "my edit"]
            subprocess.run(cmd, check=True, cwd=root, stdout=subprocess.DEVNULL)
            out = root/"my edit"
            raw = (out/"project.json").read_text()
            report = (out/"style.json").read_text()
            self.assertFalse(any(ref in raw+report for ref in refs))
            data = json.loads(report)
            self.assertEqual(len(data["references"]), 6)
            self.assertEqual([s["frames"] for s in data["shots"]], [3, 21])
            project = validate(json.loads(raw), out)
            self.assertEqual(project["fps"], 24)
            self.assertEqual([c["effect"] for c in project["clips"][:2]], ["cool", "cool"])
            self.assertEqual(project["clips"][-1]["duration"], 1)
            db = levels(out/"bed.wav")
            self.assertGreater(db[1]-db[0], 6)
            cmd[4] = refs[5]
            cmd[-1] = "unsafe"
            result = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("separately", result.stderr)
            self.assertFalse((root/"unsafe").exists())


if __name__ == "__main__":
    unittest.main()
