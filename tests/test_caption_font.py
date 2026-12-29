"""Private project font storage and rendered highlighted words."""
import base64
import io
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import karaoke
from studio import Project
from tool_captions import handle, resolve_font


class CaptionFont(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="caption font ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root/"scene.json"
        karaoke.save(self.path, dict(version=2, width=320, height=240, fps=25, clips=[
            dict(kind="text", text="Background", track=0, id="title", at=0, duration=2)]))
        self.session = Project(self.path, self.root)
        self.request = dict(project=self.session.project, locked=[], style={"size":.16},
                            words=[dict(text="Look", start=0, end=.5), dict(text="now", start=.5, end=1)])
        self.raw = next(Path(p) for p in karaoke.FONTS if Path(p).is_file()).read_bytes()
        self.upload = dict(project=self.session.project, action="font", name="My Caption.TTF",
                           encoded=base64.b64encode(self.raw).decode("ascii"))

    def test_font_preview_and_reopen(self):
        face = handle(self.session, self.upload)
        key = face["key"]
        self.assertEqual(handle(self.session, self.upload), face)
        self.assertEqual(resolve_font(self.session, key).read_bytes(), self.raw)
        self.assertEqual(len(self.session.files), 0)
        sample = handle(self.session, dict(self.request, action="preview", font=key, index=1))
        project = handle(self.session, dict(self.request, action="apply", font=key))["project"]
        self.assertEqual(project["karaokeEdit"]["font"], key)
        with Image.open(io.BytesIO(base64.b64decode(sample["png"]))) as preview:
            with Image.open(self.root/project["clips"][-1]["path"]) as actual:
                self.assertEqual(preview.tobytes(), actual.tobytes())
        self.session.save(project)
        reopened = Project(self.path, self.root)
        self.assertEqual(handle(reopened, dict(project=reopened.project, action="load"))["font"], face)
        resolve_font(self.session, key).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            handle(self.session, dict(self.request, action="apply", font=key))
        warning = handle(reopened, dict(project=reopened.project, action="load"))["warning"]
        self.assertTrue(warning)

    def test_input_boundaries(self):
        for bad in (dict(name="../user.ttf"), dict(name="test.pdf"), dict(encoded="bad *"),
                    dict(encoded="T1RUTw==")):
            with self.assertRaises(ValueError):
                handle(self.session, {**self.upload, **bad})
        with self.assertRaises(ValueError):
            handle(self.session, dict(self.request, action="apply", font="../source.ttf"))
        key = handle(self.session, self.upload)["key"]
        file = resolve_font(self.session, key)
        other = self.root/"other.ttf"
        file.rename(other)
        file.symlink_to(other)
        with self.assertRaises(ValueError):
            resolve_font(self.session, key)
