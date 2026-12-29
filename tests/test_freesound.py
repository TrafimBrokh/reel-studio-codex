"""Offline Freesound boundary tests. Only a locally generated click is decoded."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import tool_freesound as fs
import studio

URL = "https://cdn.freesound.org/previews/123/123456_678-hq.mp3"
ITEM = dict(id=123456, name="Click.wav", category="Sound effects", category_code="fx-o",
            description="A single mouse click", tags=["foley"], username="test creator",
            license=fs.CC0, duration=.1, is_remix=False, is_explicit=False,
            previews={"preview-hq-mp3": URL})
KEY = "testKeyOnly"


def response(value, length=None):
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    body = io.BytesIO(raw)
    body.headers = {"Content-Length": str(len(raw) if length is None else length)}
    body.status = 200
    return body


class Freesound(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sound effects ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.out = self.root / "mouse click.wav"
        network = patch.object(fs.urllib.request, "build_opener")
        self.network = network.start().return_value.open
        self.addCleanup(network.stop)
        key = patch.dict(os.environ, FREESOUND_API_KEY=KEY)
        key.start()
        self.addCleanup(key.stop)

    def click_mp3(self):
        wav = fs.sfx.create("click", self.root / "synthetic.wav")
        return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(wav), "-f", "mp3", "pipe:1"])

    def test_metadata_only(self):
        self.network.return_value = response(dict(results=[
            ITEM, dict(ITEM, license="Attribution"), dict(ITEM, category="Music"),
            dict(ITEM, tags=["song"]), dict(ITEM, category_code="is-p"),
            dict(ITEM, name="click_guitar.wav"), dict(ITEM, duration=99),
            dict(ITEM, description="From a sample pack"), dict(ITEM, is_remix=True),
        ], next="ignored"))
        result = fs.search("mouse & click", 10, 2)
        self.network.assert_called_once()
        req = self.network.call_args.args[0]
        self.assertEqual(req.get_header("Authorization"), "Token " + KEY)
        self.assertNotIn(KEY, req.full_url + json.dumps(result))
        self.assertNotIn(URL, json.dumps(result))
        params = parse_qs(urlsplit(req.full_url).query)
        self.assertEqual(params["query"], ["mouse & click"])
        self.assertEqual(params["page"], ["2"])
        self.assertIn('category:"Sound effects"', params["filter"][0])
        self.assertNotIn("previews", params["fields"][0])
        item, = result["results"]
        self.assertIn(ITEM["username"], item["credit"])
        self.assertEqual(item["license"], fs.CC0)
        self.assertTrue(result["more"])

    def test_nonmusical_and_opt_in(self):
        for query in ("", "music", "melody", "drum_loop", "песня"):
            with self.assertRaises(ValueError):
                fs.search(query)
        with patch.dict(os.environ, FREESOUND_API_KEY=""), self.assertRaises(ValueError):
            fs.search("door")
        for sound_id, consent in ((1, False), (1, "yes"), (0, True), ("../1", True), (True, True)):
            with self.assertRaises(ValueError):
                fs.download(sound_id, self.out, consent)
        self.network.assert_not_called()
        for change in (dict(id=123), dict(license=fs.CC0 + "fake"), dict(category_code="m-sp"),
                       dict(name="song.wav"), dict(is_explicit=True)):
            self.network.return_value = response(dict(ITEM, **change))
            with self.assertRaises(ValueError):
                fs.download(ITEM["id"], self.out, True)
        self.assertEqual(self.network.call_count, 5)
        self.assertFalse(self.out.exists())

    def test_host_id_and_transfer(self):
        for other in (URL.replace("https:", "http:"), URL.replace(".org", ".org.example"),
                      URL.replace("123456", "123457"), "file:///tmp/file", URL + "?token=bad"):
            self.network.return_value = response(dict(ITEM, previews={"preview-hq-mp3":other}))
            with self.assertRaises(ValueError):
                fs.download(ITEM["id"], self.out, True)
        self.assertEqual(self.network.call_count, 5)
        with self.assertRaises(ValueError):
            fs._NoRedirect().redirect_request(None, None, 301, "", None, URL)
        for media in (response(b"bad", 10), response(b"x", fs.MAX_BYTES + 1), response(b"bad")):
            self.network.side_effect = [response(ITEM), media]
            with self.assertRaises(ValueError):
                fs.download(ITEM["id"], self.out, True)
        self.assertFalse(list(self.root.iterdir()))

    def test_download_credit_and_collisions(self):
        self.network.side_effect = [response(ITEM), response(self.click_mp3())]
        fs.download(ITEM["id"], self.out, True)
        request = self.network.call_args.args[0]
        self.assertEqual(request.full_url, URL)
        self.assertFalse(request.has_header("Authorization"))
        with wave.open(str(self.out)) as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels()), (48000, 2))
            self.assertGreater(audio.getnframes(), 0)
        credit = self.out.with_suffix(".credit.json").read_text()
        self.assertEqual(json.loads(credit)["file"], self.out.name)
        self.assertNotIn(KEY, credit)
        self.assertNotIn(URL, credit)
        with self.assertRaises(FileExistsError):
            fs.download(ITEM["id"], self.out, True)
        self.out.unlink()
        with self.assertRaises(FileExistsError):
            fs.download(ITEM["id"], self.out, True)
        self.out.with_suffix(".credit.json").unlink()
        self.out.symlink_to("missing")
        with self.assertRaises(FileExistsError):
            fs.download(ITEM["id"], self.out, True)
        self.assertEqual(self.network.call_count, 2)

    def test_editor_preview_then_import_offline(self):
        source = self.root / "project.json"
        source.write_text(json.dumps({"version": 2, "clips": []}))
        session = studio.Project(source, self.root)
        self.network.side_effect = [response(ITEM), response(self.click_mp3())]
        result = fs.handle(session, dict(action="preview", id=ITEM["id"], confirm_sfx=True))
        self.assertFalse(session.assets)
        self.assertTrue(session.files[result["src"]].is_file())
        with self.assertRaises(ValueError):
            fs.handle(session, dict(action="import", src="../project.json"))
        asset = fs.handle(session, dict(action="import", src=result["src"]))["asset"]
        self.assertEqual(asset["kind"], "audio")
        credit = (self.root / asset["path"]).with_suffix(".credit.json")
        self.assertEqual(json.loads(credit.read_text())["source"], result["info"]["source"])
        self.assertEqual(self.network.call_count, 2)
        self.assertIn(asset["path"], studio.Project(source, self.root).assets)
        self.assertEqual(json.loads(source.read_text())["clips"], [])

    @unittest.skipUnless(shutil.which("node"), "Node required for editor script test")
    def test_editor_actions(self):
        script = SCRIPTS.parent / "assets/editor/tools/freesound.js"
        subprocess.run(["node", "-e", """
            const assert = require("node:assert/strict");
            const calls = [], controls = {};
            const get = name => controls[name] ??= {
                pause(){}, removeAttribute(){}, focus(){}, replaceChildren(){},
                add(option){this.value=option.value;}, click(){}
            };
            const box = {open:true, querySelector:get, addEventListener(){}, close(){this.open=false;}};
            global.toolDialog = () => box;
            global.registerTool = tool => tool.run();
            global.project = {clips:[]};
            global.assets = [];
            global.$ = get;
            global.toast = () => {};
            global.Option = class {constructor(name, value){this.value = value;}};
            global.request = async (endpoint, data) => {
                calls.push(data);
                const item = {id:123456, duration:.1, name:"click", credit:"cc0"};
                if(data.action==="search") return {results:[item], page:1};
                if(data.action==="preview") return {src:"media/example.wav",info:item};
                return {asset:{name:"click.wav"}};
            };
            require(process.argv[1]);
            (async () => {
                assert.equal(calls.length, 0);
                get("form input").value = "click";
                await get("form").onsubmit({preventDefault(){}});
                assert.equal(calls.length, 1);
                const agree = get('input[type="checkbox"]'), preview = get("[data-preview]");
                assert.equal(preview.disabled, true);
                agree.checked=true;
                agree.onchange();
                assert.equal(preview.disabled, false);
                await preview.onclick();
                assert.equal(calls[1].confirm_sfx, true);
                assert.equal(get("audio").src, "media/example.wav");
                assert.equal(assets.length, 0);
                await get("[data-add]").onclick();
                assert.equal(calls[2].src, "media/example.wav");
                assert.equal(assets.length, 1);
                assert.equal(box.open, false);
            })().catch(error => {console.error(error); process.exitCode = 1;});
        """, str(script)], check=True, timeout=10)

    def test_offline_demo(self):
        with patch.object(sys, "argv", ["tool_freesound", "demo", "-o", str(self.out)]), \
                patch("sys.stdout", new_callable=io.StringIO) as stdout:
            fs.main()
        self.network.assert_not_called()
        self.assertIn("synthetic", json.loads(stdout.getvalue())["origin"])
        self.assertTrue(self.out.is_file())


if __name__ == "__main__":
    unittest.main()
