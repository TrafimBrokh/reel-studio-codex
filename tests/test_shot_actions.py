"""Offline checks for source-time speech and visual action retrieval."""
import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import describe
import scenes
import shot_actions


def shots():
    return [dict(id=str(i), path="test clip.mp4", start=i, end=i+1, words=[],
                 actions=["someone opening a door"] if i == 1 else [],
                 labels=[], ocr="", speech="", thumbnail=f"{i}.jpg") for i in range(3)]


class UnifiedSearch(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def test_exact_quote_with_visual_filter_across_a_cut(self):
        rows = shots()
        scenes.attach_words(rows, [
            dict(start=.10, end=.30, text="Пока."),
            dict(start=.683, end=.97, text="Ещё,"),
            dict(start=1.023, end=1.411, text="раз!"),
            dict(start=2., end=3.2, text="Конец.")])
        self.assertEqual(rows[0]["speech"], "Пока. Ещё,")
        self.assertEqual(rows[2]["words"][0]["end"], 3)
        (self.root/"index.json").write_text(json.dumps(dict(version=1, scenes=rows)))
        raw = subprocess.check_output([sys.executable, "-B", str(SCRIPTS/"scenes.py"), "search",
                                       str(self.root), "открывает дверь", "--quote", "еще раз",
                                       "--field", "action", "--json"], text=True)
        hit, = json.loads(raw)
        self.assertEqual(hit["matched"], ["action", "speech"])
        self.assertEqual((hit["start"], hit["end"], hit["speech"]), (.683, 1.411, "Ещё, раз!"))
        self.assertEqual(hit["scene_ids"], ["0", "1"])
        self.assertEqual(hit["id"], "1")
        self.assertEqual(hit["context"][1]["actions"], rows[1]["actions"])
        self.assertFalse(scenes.quotes(rows, "пока", "door", "action"))
        self.assertFalse(scenes.quotes(rows, "раз еще"))
        self.assertFalse(scenes.quotes(rows, "пока раз"))
        self.assertFalse(scenes.quotes(rows, "раз раз"))

    def test_multiple_occurrences_word_at_cut_and_separate_sources(self):
        rows = shots()
        scenes.attach_words(rows, [dict(start=.02, end=.1, text="Now"),
                                   dict(start=.8, end=1.2, text="now!")])
        self.assertEqual([s["speech"] for s in rows], ["Now", "now!", ""])
        self.assertEqual([s["start"] for s in scenes.quotes(rows, "now")], [.02, .8])
        self.assertEqual(scenes.quotes(rows, "now")[1]["scene_ids"], ["0", "1"])
        rows[1]["path"] = "different.mp4"
        self.assertFalse(scenes.quotes(rows, "now now"))
        rows = shots()
        scenes.attach_words(rows, [dict(start=.02, end=.1, text="now"),
                                   dict(start=2.2, end=2.5, text="please")])
        self.assertFalse(scenes.quotes(rows, "now please"))
        self.assertFalse(scenes.quotes([dict(rows[0], words=[])], "now"))

    def test_auto_speech_failure_keeps_visual_index_and_strict_mode_raises(self):
        args = (Path("test clip.mp4"), self.root/"speech-1.srt", None)
        warnings = []
        with patch.object(scenes, "speech_ready", return_value=False), patch.object(scenes, "transcript") as run:
            self.assertFalse(scenes.index_speech(*args, True, warnings))
            run.assert_not_called()
        with patch.object(scenes, "speech_ready", return_value=True), \
                patch.object(scenes, "transcript", side_effect=ValueError("broken model")):
            self.assertFalse(scenes.index_speech(*args, True, warnings))
            with self.assertRaisesRegex(ValueError, "broken model"):
                scenes.index_speech(*args, False, warnings)
        self.assertEqual(len(warnings), 2)

    def test_one_whisper_call_generates_srt_and_word_timings(self):
        dst = self.root/"speech 1.srt"
        expected = [dict(start=.211, end=.457, text="Test")]
        def transcribe(command, **kwargs):
            self.assertEqual(command[-2:], ["--language", "en"])
            Path(command[command.index("--srt")+1]).write_text("1\n00:00:00,211 --> 00:00:00,457\nTest\n")
            Path(command[command.index("--words")+1]).write_text(json.dumps(expected))
            return subprocess.CompletedProcess(command, 0)
        with patch.object(scenes, "speech_ready", return_value=True), \
                patch.object(subprocess, "run", side_effect=transcribe) as run:
            self.assertEqual(scenes.index_speech(Path("demo.mov"), dst, "en", True, []), expected)
            run.assert_called_once()

    def test_local_vision_model_receives_ordered_panels_and_no_transcript(self):
        paths = []
        for color in ("red", "green", "blue"):
            paths.append(self.root/(color + ".jpg"))
            Image.new("RGB", (36, 24), color).save(paths[-1])
        rows = shots()[:1]
        rows[0]["speech"] = "confidential"
        warnings = []
        describe.annotate(rows, [paths], None, "basic", warnings)
        responses = [dict(capabilities=["vision"], model_info={"type": "local"}),
                     dict(message=dict(content='{"actions":["someone opening a door"]}'))]
        with patch.object(shot_actions, "request", side_effect=responses) as request:
            shot_actions.annotate(rows, [paths], "vision:latest", warnings)
            self.assertEqual([c.args[0] for c in request.call_args_list], ["/api/show", "/api/chat"])
            payload = request.call_args.args[1]
        self.assertFalse(warnings)
        self.assertNotIn("confidential", json.dumps(payload))
        self.assertNotIn("test clip", json.dumps(payload))
        image = Image.open(io.BytesIO(base64.b64decode(payload["messages"][0]["images"][0])))
        for i in range(3):
            pixel = image.getpixel((18 + 40*i, 12))
            self.assertEqual(pixel.index(max(pixel)), i)
        self.assertTrue(scenes.rank(rows, "открывает", "action"))

    def test_cloud_alias_and_missing_daemon_do_not_receive_frames(self):
        warnings = []
        with patch.object(shot_actions, "request") as request, patch.object(shot_actions, "strip_image") as frame:
            shot_actions.annotate(shots(), [list("abc")], "hosted:cloud", warnings)
            request.assert_not_called()
            request.return_value = dict(remote_host="remote", model_info={"x": 1}, capabilities=["vision"])
            shot_actions.annotate(shots(), [list("abc")], "alias", warnings)
            self.assertEqual(request.call_count, 1)
            request.side_effect = OSError("no daemon")
            shot_actions.annotate(shots(), [list("abc")], "offline", warnings)
            frame.assert_not_called()
        self.assertEqual(len(warnings), 3)


if __name__ == "__main__":
    unittest.main()
