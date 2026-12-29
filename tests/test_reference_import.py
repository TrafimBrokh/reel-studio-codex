"""Social media references work offline and pair only with approved local originals."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import reference_import as refs
import tool_reference_links as tool

SHORT = "https://youtu.be/abcd1234-W_?si=private"
WATCH = "https://www.youtube.com/watch?v=abcd1234-W_"
POST = "https://instagram.com/reel/abc_xyz-123/"


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.output = self.root / "new project" / "work.json"

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as buff:
            refs.main([*map(str, args), "--out", str(self.output)])
        return json.loads(buff.getvalue())

    def test_share_formats_and_tracking_removal(self):
        for raw in (SHORT, WATCH, "https://m.youtube.com/shorts/abcd1234-W_#timestamp"):
            item = refs.social_post(raw)
            self.assertEqual(item["url"], WATCH)
            self.assertEqual(item["playerUrl"], "https://www.youtube.com/embed/abcd1234-W_")
        self.assertEqual(refs.social_post(POST + "?igsh=private")["url"], POST.replace("//", "//www."))
        video = refs.social_post("https://www.tiktok.com/@author/video/123456789?ref=private")
        self.assertEqual(video["playerUrl"], "https://www.tiktok.com/player/v1/123456789")
        self.assertNotIn("private", json.dumps(video))
        self.assertEqual(refs.social_post("https://vm.tiktok.com/Ztest/?abc")["url"],
                         "https://vm.tiktok.com/Ztest/")

    def test_reject_ambiguous_or_non_social_urls(self):
        for value in (None, "/tmp/file.mov", "https://evil.example/shorts/abcd1234-W_",
                      "https://youtube.com@evil.example/watch?v=abcd1234-W_",
                      "https://www.instagram.com.evil.example/reel/abcdef/",
                      "https://tiktok.com/private/", "http://instagram.com/p/abc/",
                      "https://instagram.com/p/abc/\n", WATCH + "&v=abcdef12345",
                      "https://www.instagram.com/stories/me/12345"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                refs.social_post(value)

    def test_link_only_and_duplicate_edit(self):
        with patch("socket.getaddrinfo", side_effect=AssertionError):
            result = self.cli(SHORT, "--note", "Start on the close-up")
        project = json.loads(self.output.read_text())
        self.assertEqual(project["referenceLinks"], [result["reference"]])
        self.assertEqual(project["clips"], [])
        self.assertNotIn("private", self.output.read_text())
        with self.assertRaises(FileExistsError):
            refs.with_reference(project, WATCH)
        updated = refs.with_reference(project, WATCH, note="Another note", replace=True)
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]["note"], "Another note")
        self.assertEqual(project["referenceLinks"][0]["note"], "Start on the close-up")

    def test_preserve_project_and_rebase_video_paths(self):
        clip = self.root / "my take.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=96x96:d=0.25",
                        "-c:v", "libx264", "-threads", "1", str(clip)], check=True)
        source = self.root / "original.json"
        project = dict(version=2, fps=24, name="Пример", customField=True,
                       clips=[dict(id="clip", track=1, kind="video", path=clip.name, at=0, duration=.125)],
                       referenceLinks=[dict(url=WATCH, path=clip.name)])
        source.write_text(json.dumps(project))
        self.cli(POST, "--project", source, "--local", clip)
        saved = json.loads(self.output.read_text())
        self.assertEqual(json.loads(source.read_text()), project)
        self.assertEqual(saved["fps"], 24)
        self.assertTrue(saved["customField"])
        for row in saved["clips"] + saved["referenceLinks"]:
            self.assertEqual((self.output.parent / row["path"]).resolve(), clip)
        refs.validate(saved, self.output.parent)
        with redirect_stdout(io.StringIO()), patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            self.cli(POST)
        self.assertEqual(json.loads(self.output.read_text()), saved)

    def test_authorized_own_url_only(self):
        path = self.root / "original.mp4"
        path.touch()
        direct = "https://files.example/original.mp4?token=private"
        with patch("stream_import.fetch_source", return_value=[path]) as fetch, \
                patch.object(refs, "media_info", return_value={"kind": "video"}):
            self.cli(POST, "--video-url", direct, "--allow-host", "files.example")
        fetch.assert_called_once_with(direct, self.output.parent, allowed_hosts=["files.example"],
                                      max_files=1, max_bytes=2048 * 1024**2)
        self.assertNotIn("private", self.output.read_text())

    def test_editor_uses_only_registered_videos(self):
        session = SimpleNamespace(assets={"my.mp4": {"kind": "video"}, "other.png": {"kind": "image"}})
        data = {"project": {}, "url": POST, "path": "my.mp4", "note": "Свет"}
        row, = tool.handle(session, data)["referenceLinks"]
        self.assertEqual(row["path"], "my.mp4")
        self.assertEqual(row["note"], "Свет")
        for path in ("other.png", "../arbitrary.mp4", ["my.mp4"]):
            with self.assertRaises(ValueError):
                tool.handle(session, dict(data, path=path))

    def test_chat_shortcut_detects_pasted_posts(self):
        script = SCRIPTS.parent / "assets/editor/tools/reference_links.js"
        subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
let hook, button, sync, tool;
global.registerTool = x => { tool = x; };
global.document = {
  addEventListener(name, fn) { assert.equal(name, "reel:chat-open"); hook = fn; },
  createElement() { return {}; }
};
require(process.argv[1]);
assert.equal(tool.id, "reference-links");
const prompt = {value:"", addEventListener(name, fn){sync = fn;}};
const dialog = {querySelector(){return {prepend(x){button=x;}};}};
hook({detail:{dialog,prompt,busy:()=>false}});
assert.ok(button.hidden);
prompt.value="Пример https://www.instagram.com/reel/a123/.";sync();
assert.equal(button.hidden,false);
prompt.value="https://youtube.com.example/shorts/abcd1234-W_";sync();
assert.ok(button.hidden);
""", str(script)], check=True)


if __name__ == "__main__":
    unittest.main()
