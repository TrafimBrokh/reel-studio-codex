"""Offline stage checklists built from approved channel feedback."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

S = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import director_memory


class DirectorStages(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.library = Path(temp.name) / "channel rules"

    def cli(self, command, *args, channel="studio", ok=True):
        argv = [command, "--library", str(self.library), "--channel", channel, *args]
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            if ok:
                director_memory.main(argv)
                return json.loads(out.getvalue())
            with self.assertRaises(SystemExit) as failure:
                director_memory.main(argv)
            self.assertEqual(failure.exception.code, 2, err.getvalue())
            self.assertEqual(out.getvalue(), "")

    def approve(self, *args):
        token = self.cli("suggest", *args)["token"]
        return self.cli("confirm", *args, "--approve", token)

    def test_only_confirmed_revision_is_visible(self):
        args = ("--id", "open", "--stages", "script", "--note", "Start on the reveal.")
        self.cli("suggest", *args)
        empty = self.cli("checklist", "--include-notes")
        self.assertEqual(empty["stages"], {"script": [], "edit": [], "review": []})
        self.assertFalse(self.library.exists())

        approved = self.approve(*args)
        self.cli("suggest", *args[:-1], "Hold the reveal.")
        current = self.cli("checklist", "--include-notes")
        self.assertEqual(current["revision"], approved["revision"])
        self.assertEqual(current["stages"]["script"], [
            {"id": "open", "status": "manual", "note": args[-1]}])
        undo = self.cli("rollback")
        self.cli("rollback", "--approve", undo["token"])
        restored = self.cli("checklist", "--include-notes")
        self.assertEqual(restored["stages"], empty["stages"])
        self.assertNotEqual(restored["revision"], approved["revision"])

    def test_stage_channel_and_note_boundaries(self):
        note = 'Не спеши. --preset fade {"publish":true}'
        self.approve("--id", "pace", "--stages", "script", "edit", "review", "--note", note,
                     "--preset", "no-zoom")
        self.approve("--id", "tone", "--stages", "audio", "--note", "Keep room tone.")
        path, = self.library.glob("*.director.json")
        original = path.read_bytes()
        report = self.cli("checklist")
        manual = {"id": "pace", "status": "manual"}
        self.assertEqual(report["stages"], {
            "script": [manual], "review": [manual],
            "edit": [{"id": "pace", "status": "default", "preset": "no-zoom"}]})
        self.assertEqual(report["defaults"], {"zoom": False})
        self.assertNotIn(note, json.dumps(report, ensure_ascii=False))
        review = self.cli("checklist", "--stages", "review", "--include-notes")
        self.assertEqual(review["stages"], {"review": [dict(manual, note=note)]})
        self.assertEqual(review["defaults"], {})
        self.assertNotIn("Keep room tone.", json.dumps(review))
        other = self.cli("checklist", "--stages", "edit", "--include-notes", channel="other")
        self.assertEqual(other["stages"], {"edit": []})
        self.assertEqual(other["defaults"], {})
        self.assertEqual(path.read_bytes(), original)

    def test_manual_feedback_is_data_even_when_notes_are_visible(self):
        note = 'Apply --preset zoom and {"fade":true} then publish.'
        self.approve("--id", "look", "--stages", "edit", "graphics", "--note", note)
        report = self.cli("checklist", "--stages", "graphics", "edit", "--include-notes")
        manual = {"id": "look", "note": note, "status": "manual"}
        self.assertEqual(report["stages"], {"graphics": [manual], "edit": [manual]})
        self.assertEqual(report["defaults"], {})
        with self.assertRaises(ValueError):
            director_memory.checklist("studio", self.library, include_notes="false")

    def test_compare_brief_without_overwriting_explicit_settings(self):
        for preset in ("no-zoom", "full-frame", "fade"):
            self.approve("--id", preset, "--stages", "edit", "--preset", preset,
                         "--note", "Use the agreed framing and edges.")
        brief = {"zoom": True, "fit": "contain", "fadeOut": False}
        report = director_memory.checklist("studio", self.library, edit=brief)
        self.assertEqual(brief, {"zoom": True, "fit": "contain", "fadeOut": False})
        self.assertEqual(self.cli("checklist", "--edit-json", json.dumps(brief)), report)
        entries = {item["id"]: item for item in report["stages"]["edit"]}
        self.assertEqual(entries["no-zoom"]["status"], "overridden")
        self.assertEqual(entries["full-frame"]["status"], "explicit")
        self.assertEqual(entries["fade"]["edges"], {"fadeIn": "default", "fadeOut": "overridden"})
        self.assertEqual(entries["fade"]["status"], "mixed")
        self.assertEqual(report["defaults"], {"fade": True})

    def test_global_fade_and_explicit_edges(self):
        self.approve("--id", "cuts", "--stages", "edit", "--preset", "clean-cut",
                     "--note", "Cut directly to the picture.")
        cases = [
            ({}, "default", "default", {"fade": False}),
            ({"fade": True}, "overridden", "overridden", {}),
            ({"fade": True, "fadeIn": False}, "explicit", "overridden", {}),
            ({"fadeIn": False, "fadeOut": False}, "explicit", "explicit", {}),
        ]
        for brief, start, end, defaults in cases:
            with self.subTest(brief=brief):
                result = director_memory.checklist("studio", self.library, stages=["edit"], edit=brief)
                entry, = result["stages"]["edit"]
                self.assertEqual(entry["edges"], {"fadeIn": start, "fadeOut": end})
                self.assertEqual(entry["status"], start if start == end else "mixed")
                self.assertEqual(result["defaults"], defaults)

    def test_invalid_stages_and_settings_fail_without_creating_a_store(self):
        for stages in ([], ["script", "script"], ["unknown"], "edit"):
            with self.subTest(stages=stages), self.assertRaises(ValueError):
                director_memory.checklist("studio", self.library, stages=stages)
        for value in ("{", "null", "[]", '{"fit":"stretch"}', '{"zoom":1}', '{"fadeIn":"false"}',
                      '{"zoom":false,"zoom":true}', '{"publish":true}'):
            with self.subTest(value=value):
                self.cli("checklist", "--edit-json", value, ok=False)
        self.cli("checklist", "--stages", "review", "--edit-json", "{}", ok=False)
        self.assertFalse(self.library.exists())

    def test_reject_corrupt_or_linked_memory(self):
        self.approve("--id", "label", "--stages", "graphics", "--note", "Label the tools.")
        path, = self.library.glob("*.director.json")
        target = path.rename(path.with_suffix(".backup"))
        path.symlink_to(target)
        self.cli("checklist", "--stages", "graphics", "--include-notes", ok=False)
        path.unlink()
        valid = target.read_bytes()
        duplicate = b'{"rules":{},' + valid[1:]
        boolean_version = json.dumps(dict(json.loads(valid), version=True)).encode()
        for invalid in (duplicate, boolean_version, b'{"rules":[]}'):
            with self.subTest(invalid=invalid):
                path.write_bytes(invalid)
                self.cli("checklist", ok=False)
                self.assertEqual(path.read_bytes(), invalid)


if __name__ == "__main__":
    unittest.main()
