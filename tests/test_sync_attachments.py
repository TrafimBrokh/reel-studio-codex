"""Verify editor-only assets survive an offline round trip across project filenames."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

S = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(S))
import karaoke
import project_sync as sync
import studio
import sync_attachments as attachments
import tool_captions
import tool_grade
import tool_reference_links
import tool_sync


class SyncAttachments(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        cloud = self.root/"Private folder"
        cloud.mkdir()
        for change in (patch.dict(os.environ, {sync.ENV:str(cloud), sync.EXTRA:"", attachments.FONTS:""}),
                       patch.object(studio.Project, "queue_scenes")):
            change.start()
            self.addCleanup(change.stop)
        self.a, self.b = self.editor("First cut"), self.editor("On another Mac")

    def editor(self, name):
        folder = self.root/name
        folder.mkdir()
        path = folder/(name+".json")
        path.write_text('{"version":2,"fps":25,"clips":[]}')
        return studio.Project(path, folder)

    def transfer(self):
        sent = tool_sync.handle(self.a, dict(project=self.a.project, action="push", key="sample"))
        pulled = tool_sync.handle(self.b, dict(project=self.b.project, action="pull", key="sample",
                                             heads=sent["heads"], revision=sent["heads"][0]))
        return sent["warnings"], pulled["warnings"]

    def test_grade_lut_and_video_reference_reopen(self):
        source = self.root/"gray.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=96x64:r=25:d=1",
                        "-c:v", "libx264", "-threads", "1", str(source)], check=True)
        raw = source.read_bytes()
        asset = self.a.upload("gray.mp4", io.BytesIO(raw), len(raw))
        clip = dict(id="v1", track=0, kind="video", path=asset["path"], at=0, duration=1)
        data = dict(self.a.project, clips=[clip])
        data.update(tool_reference_links.handle(self.a, dict(project=data, path=asset["path"],
                                                            url="https://youtu.be/abcdefghijk")))
        cube = dict(name="Test.cube", text="LUT_3D_SIZE 2\n" + "0 1 0\n"*8)
        settings = {"exposure":.2}
        data = tool_grade.handle(self.a, dict(project=data, id="v1", action="apply",
                                             cube=cube, settings=settings))["project"]
        self.a.save(data)
        self.assertEqual(self.transfer(), ([], []))
        reopened = studio.Project(self.b.path, self.b.root)
        reference = reopened.project["referenceLinks"][0]["path"]
        self.assertIn(reference, reopened.assets)
        self.assertEqual((self.b.root/reference).read_bytes(), raw)
        info = tool_grade.handle(reopened, dict(project=reopened.project, id="v1", action="inspect"))
        self.assertTrue(info["graded"])
        self.assertEqual(info["settings"], settings)
        self.assertEqual(info["lut"], cube["name"])
        clip = reopened.project["clips"][0]
        self.assertEqual((self.b.root/clip["path"]).with_suffix(".cube").read_text(), cube["text"])
        restored = tool_grade.handle(reopened, dict(project=reopened.project, id="v1", action="restore"))
        self.assertEqual(restored["project"]["clips"][0]["path"], reference)
        # A local sidecar cannot bring in an unrelated file.
        note = (self.a.root/data["clips"][0]["path"]).with_suffix(".json")
        note.write_text(json.dumps(dict(source="../gray.mp4", settings={})))
        sent, received = self.transfer()
        self.assertIn(attachments.FLAT_GRADE, sent)
        self.assertIn(attachments.FLAT_GRADE, received)

    def test_font_requires_opt_in_and_stays_private(self):
        font = next((Path(p) for p in karaoke.FONTS if Path(p).is_file()), None)
        if font is None:
            self.skipTest("No test font installed")
        face = tool_captions.upload_font(self.a, "Test.ttf", base64.b64encode(font.read_bytes()).decode())
        self.a.save(dict(self.a.project, karaokeEdit=dict(font=face["key"])))
        self.assertIn(attachments.FLAT_FONT, self.transfer()[0])
        self.assertFalse(any(self.root.rglob("sync-*.ttf")))
        with self.assertRaises(ValueError):
            tool_captions.resolve_font(self.b, face["key"])
        with patch.dict(os.environ, {attachments.FONTS:"1"}):
            self.assertEqual(self.transfer(), ([], []))
            self.assertEqual(tool_captions.resolve_font(self.b, face["key"]).read_bytes(), font.read_bytes())
            self.assertFalse(self.b.files)
            self.a.save(dict(self.a.project, karaokeEdit=dict(font="../../private.ttf")))
            self.assertIn(attachments.FLAT_FONT, self.transfer()[0])

    def test_unknown_reference_cannot_introduce_a_path(self):
        self.a.save(dict(self.a.project, referenceLinks=[dict(path="../private.mp4")]))
        with self.assertRaises(ValueError):
            tool_sync.handle(self.a, dict(project=self.a.project, action="push", key="sample"))
        self.assertFalse(sync.keys())
