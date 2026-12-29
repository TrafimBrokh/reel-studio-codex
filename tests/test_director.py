"""Offline director checks with synthetic footage and a simulated local model."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

from PIL import Image

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import director
from project import validate


class Director(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.video = cls.root / "source 1.mp4"
        cls.image = cls.root / "still picture.png"
        cls.audio = cls.root / "silent bed.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=96x128:r=30:d=4",
                        "-c:v", "libx264", "-threads", "1", str(cls.video)], check=True)
        Image.new("RGB", (72, 128), "#44BB77").save(cls.image)
        with wave.open(str(cls.audio), "wb") as file:
            file.setparams((1, 2, 8000, 0, "NONE", ""))
            file.writeframes(bytes(16000 * 3))

    def test_large_brief_and_source_list(self):
        plan = director.plan("30 minutes " + "x"*7989, [self.image]*200, model="")
        self.assertEqual(len(plan["clips"]), 200)
        self.assertAlmostEqual(sum(c["duration"] for c in plan["clips"]), 1800)
        for text, count in (("x"*8001, 1), ("31 minutes", 1), ("full edit", 201)):
            with self.assertRaises(ValueError):
                director.plan(text, [self.image]*count, model="")

    def test_russian_multitrack(self):
        prompt = ('Сделай горизонтальный ролик на 5 секунд, порядок 2,1. По 1 секунде, '
                  '25 к/с, без оригинального звука, музыка 15%, теплый тон, зум, затухание, '
                  'заголовок «Без звука за 60 секунд», субтитры «Первый|Второй», финал «Конец»')
        project = director.plan(prompt, [self.video, self.audio, self.image], model="")
        self.assertEqual((project["width"], project["height"], project["fps"]), (1920, 1080, 25))
        clips = project["clips"]
        self.assertEqual([x["kind"] for x in clips[:5]], ["image", "video", "image", "video", "image"])
        self.assertEqual([x["at"] for x in clips[:5]], list(range(5)))
        self.assertEqual([clips[i]["offset"] for i in (1, 3)], [0, 3])
        self.assertEqual((clips[1]["effect"], clips[1]["volume"]), ("warm", 0))
        self.assertEqual(clips[1]["keyframes"], [dict(t=1, scale=1.1)])
        self.assertGreater(clips[0]["fadeIn"], 0)
        self.assertGreater(clips[4]["fadeOut"], 0)
        self.assertEqual((clips[5]["kind"], clips[5]["volume"], clips[5]["duration"]), ("audio", .15, 3))
        self.assertEqual([x["text"] for x in clips[6:]],
                         ["Без звука за 60 секунд", "Конец", "Первый", "Второй"])
        self.assertEqual([x["duration"] for x in clips if x.get("caption")], [62/25, 63/25])

    def test_separate_fade_edges(self):
        import brief_report
        for prompt, start, end in (("плавное появление", True, False), ("fade-out", False, True),
                                   ("fade, no fade in", False, True), ("без плавного затухания", False, False),
                                   ("плавное появление, плавное исчезновение", True, True)):
            raw = director.plan(prompt, [self.image, self.video], model="")
            self.assertEqual(bool(raw["clips"][0].get("fadeIn")), start)
            self.assertEqual(bool(raw["clips"][-1].get("fadeOut")), end)
            self.assertEqual(brief_report.build_report(prompt, raw)["status"], "met")
        self.assertEqual(director.parse('title "fade in"', 1), {"title": "fade in"})
        raw = director.plan("fade in", [self.image], model="")
        self.assertIn("fadeOut", brief_report.build_report("плавное затухание", raw)["unmet"])

    def test_tail_retime_and_explicit_repetition(self):
        project = director.plan("Last 1.5s, square, 24 fps, 2x speed, mute, no crop, black and white",
                                [self.video, self.audio], model="")
        self.assertEqual((project["width"], project["height"], project["fps"]), (1080, 1080, 24))
        shot, = project["clips"]
        self.assertEqual((shot["duration"], shot["offset"], shot["speed"]), (1.5, 1, 2))
        self.assertEqual((shot["fit"], shot["volume"], shot["effect"]), ("contain", 0, "mono"))
        with self.assertRaisesRegex(ValueError, "loop"):
            director.plan("6-second edit", [self.video], model="")
        clips = director.plan("6-second edit, loop", [self.video], model="")["clips"]
        self.assertEqual([x["duration"] for x in clips], [4, 2])
        clips = director.plan("reverse order, 10s", [self.video, self.image], model="")["clips"]
        self.assertEqual([x["duration"] for x in clips], [6, 4])

    def test_paced_cuts_stay_within_the_requested_ending(self):
        for prompt in ("Last 3 seconds, cut every 1s", "Последние 3 секунды, по 1 секунде"):
            with self.subTest(prompt=prompt):
                clips = director.plan(prompt, [self.video], model="")["clips"]
                self.assertEqual([(c["offset"], c["duration"]) for c in clips], [(1, 1), (2, 1), (3, 1)])
        clips = director.plan("Last 3s, fast, 0.5x speed", [self.video], model="")["clips"]
        self.assertEqual([c["offset"] for c in clips], [2.5, 3, 3.5])

    def test_negated_effects(self):
        for prompt, expected in [("no blur", "none"), ("без размытия", "none"),
                                 ("without blur, zoom", "none"), ("blur", "blur"),
                                 ("размытие", "blur"), ("no monochrome, blur", "blur")]:
            with self.subTest(prompt=prompt):
                clip, = director.plan(prompt, [self.video], model="")["clips"]
                self.assertEqual(clip["effect"], expected)

    def test_cli_portable_srt_and_no_overwrite(self):
        srt = self.root / "final.srt"
        srt.write_text("1\n00:00:00,500 --> 00:00:02,300\nOpening\n", encoding="utf-8")
        out = self.root / "my cuts" / "test.json"
        cmd = [sys.executable, "-B", str(S/"director.py"), "--offline", self.image.name, srt.name,
               "--prompt", '4:5, 2 seconds, captions, title "One"', "-o", str(out)]
        subprocess.run(cmd, check=True, cwd=self.root, capture_output=True)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["clips"][0]["path"], "../still picture.png")
        project = validate(data, out.parent)
        self.assertEqual(project["height"], 1350)
        cue = project["clips"][-1]
        self.assertTrue(cue["caption"])
        self.assertEqual((cue["at"], cue["duration"], cue["text"]), (.5, 1.5, "Opening"))
        self.assertNotEqual(subprocess.run(cmd, cwd=self.root, capture_output=True).returncode, 0)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), data)

    def test_fractional_cut_boundaries(self):
        project = director.plan("order 2,1, 2.5 seconds, cut every 0.5s, 25 fps",
                                [self.image, self.video], model="")
        clips = project["clips"]
        self.assertEqual([round(x["at"] * 25) for x in clips], [0, 13, 25, 38, 50])
        self.assertEqual(round(sum(x["duration"] for x in clips) * 25), 63)
        self.assertEqual([x["kind"] for x in clips], ["video", "image", "video", "image", "video"])

    def test_invalid_or_missing_inputs(self):
        for prompt in ("", "0s", "601s", "order 2", "order 1,1", "3 fps", "add music",
                       "subtitles", "0x speed", "source 125%", 'captions "Empty | "'):
            with self.subTest(prompt=prompt), self.assertRaises(ValueError):
                director.plan(prompt, [self.video], model="")
        with self.assertRaises(ValueError):
            director.plan("short reel", [self.audio], model="")

    @patch.dict(os.environ, {"REEL_DIRECTOR_MODEL": "local:small"})
    @patch("director.http.client.HTTPConnection")
    def test_local_model_is_opt_in_and_constrained(self, connect):
        director.plan("title \"http://example.org\"", [self.video], model="")
        with self.assertRaises(ValueError):
            director.plan("test", [self.video], model="model:cloud")
        connect.assert_not_called()
        response = connect.return_value.getresponse.return_value
        response.status = 200

        def reply(fields):
            response.read.return_value = json.dumps(dict(done=True, message=dict(
                role="assistant", content=json.dumps(fields)))).encode()
            return director.plan("A short punchy hook", [self.video, self.image])

        result = reply(dict(seconds=1, order=[2], title="Hello"))
        connect.assert_called_once_with("127.0.0.1", 11434, timeout=60)
        method, route, body, _ = connect.return_value.request.call_args.args
        self.assertEqual((method, route), ("POST", "/api/chat"))
        self.assertFalse(json.loads(body)["format"]["additionalProperties"])
        for path in (self.video, self.image):
            self.assertNotIn(path.name, body)
        self.assertEqual(result["clips"][0]["path"], str(self.image))
        self.assertEqual(result["clips"][1]["text"], "Hello")
        for invalid in [dict(path="unlisted.mp4"), dict(order=[True]), dict(seconds=float("nan")),
                        dict(order=[3]), dict(fps=24.0), dict(title=""), dict(loop="yes"), []]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                reply(invalid)
        response.status = 307
        with self.assertRaises(ValueError):
            reply(dict(seconds=1))


if __name__ == "__main__":
    unittest.main()
