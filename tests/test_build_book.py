"""Offline edit-ledger checks against synthetic media and hand-computed cut times."""
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import build_book


def section(text, title):
    return text.split("## " + title, 1)[1].split("\n## ", 1)[0]


class BuildBook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="edit ledger ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=25:d=10",
                        "-c:v", "mpeg4", "-threads", "1", str(cls.root/"ridge.mp4")], check=True)
        Image.new("RGB", (64, 64), "white").save(cls.root/"map.png")
        with wave.open(str(cls.root/"voice.wav"), "wb") as file:
            file.setparams((1, 2, 8000, 0, "NONE", ""))
            file.writeframes(bytes(2*8000*10))

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.project = self.folder/"project.json"
        self.out = self.folder/"build.md"
        film = dict(kind="video", path="../ridge.mp4", track=1)
        still = dict(kind="image", path="../map.png", track=3)
        self.voice = dict(id="narration", kind="audio", role="voice", track=0,
                          path="../voice.wav", at=0, duration=10, volume=.8)
        self.data = dict(version=2, fps=25, trackSettings={"0": {"gain": .5}, "4": {"hidden": True}},
                         clips=[
            dict(film, id="finale", at=2, duration=8, offset=5.5, speed=.5),
            dict(still, id="map", at=1.2, duration=1.2),
            dict(film, id="insert", track=2, at=.4, duration=1.2, offset=6, volume=0),
            dict(film, id="start", at=0, duration=2, offset=1, speed=2),
            dict(still, id="unused", track=4, at=2.4, duration=7.6),
            dict(still, id="karaoke-0", track=5, at=2.4, duration=7.6, karaoke=True),
            dict(id="subtitle", kind="text", caption=True, text="The summit", track=6,
                 at=.8, duration=.4),
            self.voice])
        self.save()

    def save(self):
        self.project.write_text(json.dumps(self.data))

    def book(self, **options):
        result = build_book.write_book(self.project, self.out, **options)
        self.assertEqual(result, self.out)
        return self.out.read_text(encoding="utf-8")

    def test_retained_ranges_stack_and_effective_audio(self):
        original = self.project.read_bytes()
        ledger = self.book()
        self.assertEqual(self.project.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o600)
        self.assertNotIn(str(self.root), ledger)
        stack = section(ledger, "Track stack")
        self.assertLess(stack.index("| insert |"), stack.index("| finale |"))
        for value in ("ridge.mp4", "voice.wav", "1.000–5.000", "5.500–9.500", "6.000–7.200"):
            self.assertIn(value, stack)
        self.assertIn("The summit", section(ledger, "Speech and inserts"))
        audio = section(ledger, "Audio")
        self.assertIn("narration", audio)
        self.assertIn("(voice)", audio)
        self.assertIn("voice.wav", audio)
        self.assertIn("0.4×", audio)
        self.assertIn("## Wrap", ledger)
        with self.assertRaises(FileExistsError):
            build_book.write_book(self.project, self.out)
        self.assertEqual(self.out.read_text(), ledger)

    def test_overlapping_inserts_hidden_tracks_and_karaoke(self):
        ledger = self.book()
        coverage = section(ledger, "Picture coverage")
        # 0.4–1.6 video and 1.2–2.4 still occupy two seconds in total.
        self.assertIn("2.000 / 10.000 s (20.0%)", coverage)
        self.assertIn("0.000–0.400", coverage)
        self.assertIn("2.400–10.000", coverage)
        self.assertIn("still", coverage.lower())
        self.assertIn("animation", coverage.lower())
        opening = section(ledger, "Opening")
        self.assertIn("3.000", opening)
        self.assertIn("8.000", opening)

    def test_explicit_picture_track_changes_coverage(self):
        # With the video insert as the story, only the map is above it.
        coverage = section(self.book(track=2), "Picture coverage")
        self.assertIn("1.200 / 10.000 s (12.0%)", coverage)

    def test_explicit_hidden_picture_track_is_rejected(self):
        with self.assertRaises(ValueError):
            build_book.write_book(self.project, self.out, track=4)
        self.assertFalse(self.out.exists())

    def test_sustained_zero_opacity_and_muted_voice(self):
        picture = next(clip for clip in self.data["clips"] if clip["id"] == "map")
        picture.update(opacity=0, keyframes=[dict(t=.8, opacity=0), dict(t=1.2, opacity=1)])
        self.data["trackSettings"]["0"]["mute"] = True
        self.save()
        ledger = self.book()
        # A fade from zero contributes the final 0.4 seconds of the map.
        coverage = section(ledger, "Picture coverage")
        self.assertIn("1.600 / 10.000 s (16.0%)", coverage)
        self.assertIn("1.600–2.000", coverage)
        self.assertIn("muted", section(ledger, "Audio"))

    def test_timeline_words_use_half_open_boundaries(self):
        words = self.folder/"edited words.json"
        words.write_text(json.dumps([
            dict(start=.2, end=.4, text="before"),
            dict(start=.4, end=.6, text="trail"),
            dict(start=1.6, end=2, text="village"),
            dict(start=2.4, end=2.6, text="after")]))
        speech = section(self.book(words=words), "Speech and inserts")
        self.assertNotIn("The summit", speech)
        self.assertIn("| before | — |", speech)
        self.assertIn("| trail | insert 0.400–0.600 |", speech)
        self.assertIn("| village | map 1.600–2.000 |", speech)
        self.assertIn("| after | — |", speech)

    def test_fractional_frame_boundary_has_no_phantom_overlap(self):
        self.data["fps"] = 30
        clip = next(c for c in self.data["clips"] if c["id"] == "insert")
        clip.update(at=1/30, duration=1/30)
        self.save()
        words = self.folder/"words.json"
        words.write_text(json.dumps([dict(start=0, end=1/30, text="Before"),
                                     dict(start=2/30, end=.1, text="After")]))
        speech = section(self.book(words=words), "Speech and inserts")
        self.assertIn("| Before | — |", speech)
        self.assertIn("| After | — |", speech)

    def test_collapsed_whisper_token_is_a_point_cue(self):
        words = self.folder/"words.json"
        words.write_text(json.dumps([dict(start=.8, end=.8, text="Peak"),
                                     dict(start=.8, end=1, text="view")]))
        speech = section(self.book(words=words), "Speech and inserts")
        point = next(row for row in speech.splitlines() if "Peak" in row)
        self.assertIn("point cue", point.lower())
        self.assertIn("0.800", point)
        self.assertNotIn("insert", point)
        self.assertIn("| view | insert 0.800–1.000 |", speech)

    def test_invalid_times_do_not_leave_a_book(self):
        words = self.folder/"invalid.json"
        for start, end in [(-1, 0), (1, .9), (0, 11), (False, 1), (0, float("nan"))]:
            with self.subTest(start=start, end=end):
                words.write_text(json.dumps([dict(start=start, end=end, text="test")]))
                with self.assertRaises(ValueError):
                    build_book.write_book(self.project, self.out, words=words)
                self.assertFalse(self.out.exists())

    def test_advisory_matches_cannot_create_an_insert(self):
        matches = self.folder/"matches.json"
        matches.write_text(json.dumps(dict(cues=[
            dict(at=.4, wordAt=.6, text="ridge", clip="insert", scene=0, score=.8,
                 duration=1.2, offset=6, evidence="visual"),
            dict(at=3, text="forest", skip="no match"),
            dict(at=5, text="lake", clip="missing", duration=3, offset=0)])))
        ledger = self.book(assembly=matches)
        decisions = section(ledger, "Assembly decisions")
        self.assertIn("scene 0", decisions)
        self.assertIn("shift -0.200 s", decisions)
        self.assertIn("visual", decisions)
        self.assertIn("no match", decisions)
        self.assertIn("forest", decisions)
        self.assertIn("2.000 / 10.000 s (20.0%)", section(ledger, "Picture coverage"))
        self.assertNotIn("missing", section(ledger, "Track stack"))

    def test_cli_from_another_directory_and_audio_only(self):
        self.data["clips"] = [self.voice]
        self.save()
        subprocess.run([sys.executable, "-B", str(SCRIPTS/"build_book.py"), str(self.project),
                        "--out", str(self.out)], cwd=self.root, capture_output=True, check=True)
        ledger = self.out.read_text()
        self.assertIn("voice.wav", section(ledger, "Track stack"))
        self.assertIn("No visible story picture", section(ledger, "Picture coverage"))
        self.assertIn("background only", section(ledger, "Wrap"))
        self.assertNotIn("ridge.mp4", ledger)

    def test_cuts_used_only_when_no_caption_timing_remains(self):
        self.data["clips"] = [clip for clip in self.data["clips"] if not clip.get("caption")]
        self.save()
        assembly = self.folder/"review.json"
        assembly.write_text(json.dumps(dict(cuts=[
            dict(id="start", file="../ridge.mp4", at=0, duration=2, offset=1,
                 speed=2, text="Watch the sunlight"),
            dict(id="finale", file="../ridge.mp4", at=2, duration=8, offset=0,
                 speed=.5, text="Old take")],
            broll=dict(cues=[dict(at=3, text="river", skip="no room")]))))
        ledger = self.book(assembly=assembly)
        self.assertIn("Watch the sunlight", section(ledger, "Speech and inserts"))
        self.assertNotIn("Old take", section(ledger, "Speech and inserts"))
        self.assertIn("no room", section(ledger, "Assembly decisions"))

    def test_matching_id_and_timing_do_not_restore_replaced_or_retimed_speech(self):
        self.data["clips"] = [clip for clip in self.data["clips"] if not clip.get("caption")]
        self.save()
        assembly = self.folder/"review.json"
        assembly.write_text(json.dumps(dict(cuts=[
            dict(id="start", file="../ridge.mp4", at=0, duration=2, offset=1,
                 speed=1, text="Old rate"),
            dict(id="finale", file="../map.png", at=2, duration=8, offset=5.5,
                 speed=.5, text="Old source")])))
        speech = section(self.book(assembly=assembly), "Speech and inserts")
        self.assertNotIn("Old rate", speech)
        self.assertNotIn("Old source", speech)

    def test_trim_source_timing_shift_and_repeat(self):
        self.data["clips"].append(dict(id="repeat", kind="video", path="../ridge.mp4",
                                      at=7, duration=1, track=2, volume=0))
        self.save()
        assembly = self.folder/"assembly.json"
        assembly.write_text(json.dumps(dict(
            trims=[dict(file="../ridge.mp4", start=1.5, end=2, reason="silence")],
            broll=dict(cues=[dict(at=.4, wordAt=.392, clip="insert", text="forest",
                                  evidence="filename", scene="../private/scene22")]))))
        ledger = self.book(assembly=assembly)
        decisions = section(ledger, "Assembly decisions")
        self.assertIn("source 1.500–2.000 · silence", decisions)
        self.assertIn("word 0.392 s · shift +0.008 s · filename", decisions)
        self.assertIn("scene22", decisions)
        self.assertNotIn("../private", decisions)
        self.assertIn("repeated insert source", section(ledger, "Picture coverage"))

    def test_other_project_cannot_inherit_nearby_evidence(self):
        (self.folder/"review.md").write_text("Another version")
        self.project = self.folder/"alternative.json"
        self.save()
        self.assertNotIn("review.md", self.book())

    def test_unrelated_or_nested_assembly_data_rejected(self):
        assembly = self.folder/"invalid.json"
        for data in ({"unrelated": True}, {"cues": [{"at": 0, "text": {"private": "note"}}]}):
            assembly.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                build_book.write_book(self.project, self.out, assembly=assembly)
            self.assertFalse(self.out.exists())

    def test_evidence_links_and_markdown_are_safe(self):
        self.data["name"] = "Mountain\n## Fake"
        self.data["clips"][-2]["text"] = "Peak | [open](https://test.invalid)\n<img src=x>"
        self.save()
        proof = self.folder/"QA #1 (cut).md"
        proof.write_text("A private note")
        (self.folder/"review.md").write_text("Review")
        ledger = self.book(evidence=[proof])
        self.assertNotIn("\n## Fake", ledger)
        self.assertNotIn("[open](", ledger)
        self.assertIn(r"\<img src=x\>", ledger)
        self.assertIn("Peak", ledger)
        self.assertNotIn("A private note", ledger)
        evidence = section(ledger, "Evidence")
        self.assertIn("(./QA%20%231%20%28cut%29.md)", evidence)
        self.assertIn("(./review.md)", evidence)
        self.assertNotIn("export/export.mp4", evidence)

    def test_evidence_cannot_escape_delivery(self):
        alias = self.folder/"alias.md"
        alias.symlink_to(self.project)
        parent = self.folder/"redirect"
        parent.symlink_to(self.root, target_is_directory=True)
        for file in (self.root/"map.png", alias, parent/"map.png", self.folder,
                     self.folder/"absent.md"):
            with self.subTest(file=file):
                with self.assertRaises((ValueError, FileNotFoundError)):
                    build_book.write_book(self.project, self.out, evidence=[file])
                self.assertFalse(self.out.exists())

    def test_dangling_output_link_is_never_followed(self):
        destination = self.folder/"unexpected.md"
        self.out.symlink_to(destination)
        with self.assertRaises((FileExistsError, ValueError)):
            build_book.write_book(self.project, self.out)
        self.assertTrue(self.out.is_symlink())
        self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
