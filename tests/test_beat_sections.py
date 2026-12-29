"""Section-aware editing with generated measurement impulses and stills only."""
import array
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
from beat_sections import instructions, plan
from beats import analyze
from mix import mix
from project import validate
from studio import Project
from tool_beats import handle


def impulses(path, amplitudes, start=0):
    data = array.array("h", [0]*(round(start*8000)+len(amplitudes)*4000+8000))
    for i, amplitude in enumerate(amplitudes):
        pos = round(start*8000)+i*4000
        data[pos:pos+16] = array.array("h", [amplitude]*16)
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        file.writeframes(data.tobytes())


class SectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="section test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.wav = self.root/"контроль.wav"
        self.voice = self.root/"voice test.wav"
        self.image = self.root/"frame one.png"
        Image.new("RGB", (96, 128), "orange").save(self.image)
        impulses(self.wav, [x for value in (10000, 24000, 10000, 24000)
                            for _ in range(2) for x in (value,) + (int(.8*value),)*3], start=1)
        impulses(self.voice, [9000]*34, start=.125)

    def test_edit_by_section_and_end_on_last_hit(self):
        out = self.root/"new edit"/"cuts.json"
        request = "Режь по каждой доле в припеве, реже в куплете и закончи на последнем акценте."
        run = subprocess.run([sys.executable, "-B", str(S/"beats.py"), self.wav.name,
                              self.image.name, "--start", "1", "--prompt", request, "--fps", "25",
                              "--dialogue", self.voice.name, "--out", str(out)],
                             cwd=self.root, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        project = json.loads(out.read_text())
        report = project["beatSync"]
        self.assertEqual(report["pulses"], [i/2 for i in range(32)])
        self.assertEqual(report["downbeats"], list(range(0, 16, 2)))
        self.assertEqual([(s["start"], s["kind"], s["stride"], s["drop"], s.get("repeatOf"))
                          for s in report["sections"]],
                         [(0, "verse", 4, False, None), (4, "chorus", 1, True, None),
                          (8, "verse", 4, False, 1), (12, "chorus", 1, True, 2)])
        self.assertEqual(report["cutFrames"],
                         [50, 100, 113, 125, 138, 150, 163, 175, 188, 200, 250, 300, 313, 325, 338, 350, 363, 375])
        self.assertEqual(report["endFrame"], 388)
        self.assertTrue(all(not Path(c["path"]).is_absolute() for c in project["clips"]))
        clips = validate(project, out.parent)["clips"]
        self.assertEqual([c["volume"] for c in clips[:-2]], [0]*19)
        self.assertEqual([(c["duration"], c["offset"], c["volume"]) for c in clips[-2:]],
                         [(15.52, 1, .25), (15.52, 0, 1)])
        self.assertEqual(clips[-1]["role"], "voice")
        self.assertAlmostEqual(clips[-3]["at"]+clips[-3]["duration"], 15.52)

        # Check the final attack is actually audible. Dialogue test impulses
        # are independently offset by 125 ms and must survive the visual cuts.
        audio = self.root/"mix.wav"
        self.assertTrue(mix(validate(project, out.parent), audio))
        with wave.open(str(audio), "rb") as file:
            self.assertEqual(file.getnframes(), 744960)
            sound = array.array("h", file.readframes(file.getnframes()))[::2]
        self.assertGreater(max(sound[744000:]), 500)
        for i in range(31):
            at = i*24000 + 6000
            self.assertGreater(max(sound[at:at+480]), 2000)

    def test_recover_quiet_accents_without_filling_silence(self):
        amplitudes = [4500]*8 + [26000]*8 + [4500]*8
        amplitudes[19] = 0
        impulses(self.wav, amplitudes)
        _, report = analyze(self.wav, 0, 13, 30)
        self.assertEqual(report["pulses"], [i/2 for i in range(24) if i != 19])
        self.assertEqual(report["sections"][1]["start"], 4)

    def test_recurrence_with_equal_energy(self):
        low, high = [0]*600, [0]*600
        for i in range(12):
            band = high if 4 <= i < 8 else low
            band[i*50] = 100
        _, report = plan([low, high], [i/2 for i in range(12)], 6, 30)
        self.assertEqual([s["kind"] for s in report["sections"]], ["chorus", "verse", "chorus"])
        self.assertEqual(report["sections"][-1]["repeatOf"], 1)
        self.assertEqual(report["sections"][-1]["basis"], "recurrence")

    def test_hold_priorities_and_parse(self):
        points, report = analyze(self.wav, 1, 17, 30,
                                 prompt="verse every 2 beats, hold the drop and repeat every 4")
        self.assertEqual([s["stride"] for s in report["sections"]], [2, 0, 4, 4])
        self.assertEqual(points, [0, 30, 60, 90, 120, 240, 300, 360, 420, 510])
        self.assertEqual(instructions("cut on downbeats and hold the chorus", 3), ({"all": 3, "chorus": 0}, False))
        self.assertEqual(instructions("куплет каждые 2 доли, припев по тактам, удержать дроп", 4),
                         ({"verse": 2, "chorus": 4, "drop": 0}, False))
        for bad in ["verse every 0", "chorus every 250", "make it pretty", "hold verse chorus"]:
            with self.assertRaises(ValueError):
                instructions(bad, 4)

    def test_pickup_and_uncertain_structure(self):
        levels = [0]*650
        for n in range(13):
            levels[50*n] = 100 if n % 3 == 1 else 60
        points, report = plan([levels, levels], [i/2 for i in range(13)], 6.5, 24, 3,
                              "downbeats, hold the drop")
        self.assertEqual(report["downbeats"], [.5, 2, 3.5, 5])
        self.assertEqual(report["unmatched"], ["drop"])
        self.assertEqual(report["sections"][0]["kind"], "steady")
        self.assertEqual(points, [0, 12, 48, 84, 120, 156])
        impulses(self.wav, [0]*12)
        with self.assertRaisesRegex(ValueError, "No clear pulse"):
            analyze(self.wav, 0, 7, 24)

    def test_editor_keeps_dialogue_captions_and_locks(self):
        file = self.root/"rough.json"
        clips = [dict(id="bed", kind="audio", path=self.wav.name, offset=1, track=0, at=2, duration=17),
                 dict(id="voice", kind="audio", path=self.voice.name, role="voice", at=0, duration=18, track=1),
                 dict(id="caption", kind="text", text="Hello", track=4, at=1, duration=5, caption=True)]
        file.write_text(json.dumps(dict(version=2, fps=24, clips=clips, custom=77)))
        session = Project(file, self.root, assets=[self.image])
        data = dict(id="bed", project=session.project, paths=[self.image.name],
                    prompt="hold verse, chorus every beat, finish on last hit", locked=[2])
        result = handle(session, data)
        updated = result["project"]
        self.assertEqual(updated["custom"], 77)
        self.assertEqual(updated["clips"][1:3], clips[1:])
        self.assertEqual(session.project["clips"], clips)
        self.assertEqual(result["track"], 3)
        self.assertEqual(updated["clips"][0]["duration"], 373/24)
        self.assertEqual(updated["clips"][3]["at"], 2)
        self.assertEqual(updated["clips"][3]["duration"], 4)
        self.assertEqual(updated["clips"][-1]["path"], self.image.name)
        self.assertTrue(result["trimmed"])
        with self.assertRaisesRegex(ValueError, "Разблокируйте"):
            handle(session, dict(data, locked=[0]))
        with self.assertRaisesRegex(ValueError, "импортируйте"):
            handle(session, dict(data, paths=["../fake.mp4"]))
        with self.assertRaisesRegex(ValueError, "метки речи"):
            handle(session, dict(data, id="voice"))
