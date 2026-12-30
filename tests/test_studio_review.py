"""Verify the editor review path with a disposable project and the real renderer."""
from pathlib import Path
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import studio
import tool_film_review as review


class EditorReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        src = self.root/"example.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x240:d=1:r=30",
                        "-c:v", "libx264", "-threads", "1", str(src)], check=True)
        project = dict(version=2, name="Test", fps=30, width=160, height=240, clips=[
            dict(id="v", track=0, kind="video", path=src.name, at=0, duration=1),
            dict(id="t", track=1, kind="text", text="Hello", x=.98, y=.96, fontSize=22, at=0, duration=1)])
        self.file = self.root/"edit.json"
        self.file.write_text(json.dumps(project))
        self.session = studio.Project(self.file, self.root)
        self.project = copy.deepcopy(self.session.project)

    def call(self, action, **opts):
        with self.session.lock:
            return review.handle(self.session, dict(action=action, project=self.project, **opts))

    def result(self, expected="done"):
        until = time.monotonic()+80
        while time.monotonic() < until:
            state = self.call("status")
            if state["state"] != "running":
                self.assertEqual(state["state"], expected, state.get("error"))
                return state
            time.sleep(.12)
        self.fail("Review worker stalled")

    @unittest.skipUnless(sys.platform == "darwin", "Native video renderer")
    def test_verify_and_apply_without_mutating_sources(self):
        before = self.file.read_bytes()
        self.assertEqual(self.call("status")["state"], "idle")
        response = self.call("start", fix=True, frames=True, opening=True, csv="seconds,retention_percent\n0,100\n1,67")
        state = self.result()
        self.assertEqual(state["id"], response["id"])
        self.assertTrue(state["reuse"])
        self.assertTrue(state["report"]["repair"]["changes"])
        self.assertEqual(state["report"]["retention"]["points"][-1]["percent"], 67)
        self.assertEqual(len(state["report"]["opening"]["frames"]), 4)
        for key in ("original", "fixed", "html", "json", "sheet", "notes", "opening", "openingNotes"):
            path = self.session.files[state["links"][key]]
            self.assertTrue(path.is_file() and path.stat().st_size)
        self.assertEqual(self.session.files[state["links"]["sheet"]].name, "contact-sheet.jpg")
        self.assertEqual(self.session.files[state["links"]["notes"]].name, "review.md")
        with self.assertRaises(ValueError):
            self.call("apply", id=state["id"], locked=[1])
        new = self.call("apply", id=state["id"])["project"]
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(self.session.project, self.project)
        self.assertLess(new["clips"][1]["y"], .82)
        self.assertEqual(new["clips"][0], self.project["clips"][0])
        self.project["name"] = "Changed"
        self.assertFalse(self.call("status")["current"])
        with self.assertRaises(ValueError):
            self.call("apply", id=state["id"])

    def test_options_and_unsupported_actions(self):
        with patch.dict(os.environ, REEL_CHAT_MODEL="", REEL_REVIEW_MODEL=""):
            for options in (dict(vision=True), dict(vision="true"), dict(locked=[-1]),
                            dict(locked=[False]), dict(csv="a"*(2*1024**2+1)),
                            dict(gemini=1), dict(gemini="true"), dict(frames="false")):
                with self.assertRaises(ValueError):
                    self.call("start", **options)
        with self.assertRaises(ValueError):
            self.call("apply", id="unknown")
        with self.assertRaises(ValueError):
            self.call("open")

    def test_gemini_requires_key_and_one_use_consent_for_exact_cut(self):
        with patch.dict(os.environ, GEMINI_API_KEY="  "):
            self.assertFalse(self.call("status")["geminiReady"])
            with self.assertRaises(ValueError):
                self.call("prepareGemini")
        with patch.dict(os.environ, GEMINI_API_KEY="fake-private-key"), patch.object(review.threading, "Thread") as run:
            info = self.call("status")
            self.assertTrue(info["geminiReady"])
            self.assertNotIn("fake-private-key", json.dumps(info))
            with self.assertRaises(ValueError):
                self.call("start", gemini=True)
            code = self.call("prepareGemini")["token"]
            self.project["clips"][1]["text"] = "Updated"
            with self.assertRaises(ValueError):
                self.call("start", gemini=True, geminiToken=code)
            code = self.call("prepareGemini")["token"]
            video = self.root/"example.mp4"
            updated = video.stat().st_mtime_ns+1000000000
            os.utime(video, ns=(updated, updated))
            with self.assertRaises(ValueError):
                self.call("start", gemini=True, geminiToken=code)
            code = self.call("prepareGemini")["token"]
            self.session.gemini_pending["expires"] = 0
            with self.assertRaises(ValueError):
                self.call("start", gemini=True, geminiToken=code)
            code = self.call("prepareGemini")["token"]
            with patch.dict(os.environ, GEMINI_API_KEY=""), self.assertRaises(ValueError):
                self.call("start", gemini=True, geminiToken=code)
            run.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "Native video renderer")
    def test_gemini_uses_fresh_export_and_does_not_repeat_or_apply_notes(self):
        original = self.root/"example.mp4"
        self.session.last_full_export = (self.project, original)
        client = Mock(return_value=dict(model="demo", summary="Demo", deleted=True, hasAudio=False, notes=[
            dict(start=.1, end=.5, priority="high", category="story", issue="Hello", suggestion="Delete clip")]))
        with patch.dict(os.environ, GEMINI_API_KEY="fake-private-key"), \
                patch.dict(sys.modules, gemini_review=SimpleNamespace(review=client)):
            self.assertTrue(self.call("status")["reuse"])
            code = self.call("prepareGemini")["token"]
            self.assertNotIn(code, json.dumps(self.call("status")))
            client.assert_not_called()
            self.call("start", gemini=True, geminiToken=code)
            result = self.result()
            video = self.session.files[result["links"]["original"]]
            self.assertNotEqual(video, original)
            client.assert_called_once_with(video, allow_upload=True)
            self.assertEqual(result["report"]["gemini"], client.return_value)
            self.assertNotIn("fake-private-key", json.dumps(result))
            self.assertNotIn(code, json.dumps(result))
            with self.assertRaises(ValueError):
                self.call("apply", id=result["id"])
            with self.assertRaises(ValueError):
                self.call("start", gemini=True, geminiToken=code)
            self.call("start")
            self.assertFalse(self.result()["report"]["gemini"])
            self.assertEqual(client.call_count, 1)

    def test_approval_is_specific_to_spoken_lines(self):
        opts = dict(allowScript=True, scriptText="Hello\nGoodbye")
        with patch.object(review, "_gemini_ready", return_value=True):
            for invalid in [dict(scriptText="Hello"), dict(allowScript=True),
                            dict(allowScript=1, scriptText="Hello"), dict(allowScript=True, scriptText=42)]:
                with self.assertRaises(ValueError):
                    self.call("prepareGemini", **invalid)
            with self.assertRaises(ValueError):
                self.call("start", **opts)
            for original, altered in [({}, opts), (opts, {}), (opts, dict(opts, scriptText="Different"))]:
                approval = self.call("prepareGemini", **original)
                self.assertEqual(approval["lineCount"], 2 if original else 0)
                self.assertNotIn("Goodbye", repr(self.session.gemini_pending))
                with self.assertRaises(ValueError):
                    self.call("start", gemini=True, geminiToken=approval["token"], **altered)
                self.assertIsNone(self.session.gemini_pending)
            code = self.call("prepareGemini", **opts)["token"]
            _, snapshot = review._consume_gemini(self.session, dict(opts, project=self.project, geminiToken=code))
            self.assertEqual(snapshot, b"Hello\nGoodbye")
            self.assertNotIn("Goodbye", self.file.read_text())

    def test_source_change_after_render_blocks_gemini(self):
        video = self.root/"example.mp4"

        def fake(upload, folder, progress, **kwargs):
            updated = upload.stat().st_mtime_ns+1000000000
            os.utime(upload, ns=(updated, updated))
            progress("gemini")
            transfer()

        transfer = Mock()
        with patch.dict(os.environ, GEMINI_API_KEY="fake-private-key"), \
                patch.object(review.film_review, "review", fake), \
                patch.object(review.timeline, "render", return_value=video):
            code = self.call("prepareGemini")["token"]
            self.call("start", gemini=True, geminiToken=code)
            state = self.result("error")
            self.assertNotIn("fake-private-key", state["error"])
            transfer.assert_not_called()

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for editor tests")
    def test_explicit_browser_confirmation_and_escaped_review(self):
        frontend = Path(review.__file__).resolve().parents[1]/"assets/editor/tools/film-review.js"
        # Exercise the actual tool against a small local dialog, with no network or API key.
        script = r"""
const assert = require("node:assert/strict");
const nodes = {}, calls = [];
const find = key => nodes[key] ??= {files: [], checked: false, after() {}, addEventListener() {},
  classList: {add() {}, remove() {}}, querySelector: find, querySelectorAll: () => []};
const dialog = find("dialog"), body = find(".tool-body");
dialog.open = true;
let approve = false, open, prompts = 0;
const context = {TextDecoder,
  project: {name: "Private", clips: [{}]}, locked: new Set(), snapshot: () => "project",
  length: () => 1, clock: String, esc: s => String(s).replaceAll("<", "&lt;"),
  $: find, document: {createElement: find}, toolDialog: () => dialog,
  registerTool(tool) {open = tool.run;},
  window: {confirm(text) {
    assert.match(text, /Private/); assert.match(text, /Google Gemini/); assert.match(text, /плату/);
    prompts++; return approve;
  }},
  async request(path, data) {
    calls.push(data);
    if (data.action === "status") return {state: "idle", geminiReady: true};
    if (data.action === "prepareGemini") return {token: "consent", lineCount: 1};
    return {state: "done", links: {}, current: true, lineNotes: [{message: "Missing <img>"}], report: {
      quality: {issues: [], summary: {}, samples: 1, duration: 1}, warnings: [],
      director: {summary: {}, segments: [], recommendations: []},
      opening: {frames: [{}], observations: ["<script>"], review_requests: [{time_s: .25, question:"Look"}]},
      gemini: {model: "test", summary: "<script>", coverage: [
        {line: 1, start: null, suggestion: "<img>", audio: "missing"}], notes: [
        {start: 0.3, priority: "high", category: "audio", issue: "<img>", suggestion: "Listen"}]}
    }};
  }
};
require("node:vm").runInNewContext(require("node:fs").readFileSync(process.argv[1],"utf8"), context);
(async () => {
  open(); await new Promise(resolve => setImmediate(resolve));
  const flag = find(".fr-gemini"), start = find(".fr-start");
  assert.equal(flag.checked, false);
  flag.checked = true; await start.onclick();
  assert.equal(flag.checked, false);
  assert.deepEqual(calls.map(c => c.action), ["status", "prepareGemini"]);
  assert.equal(calls.at(-1).scriptText, undefined);
  find(".fr-share").checked = true;
  find(".fr-spoken").files = [{name: "spoken.txt", size: 2, arrayBuffer: async()=>Buffer.from("Hi")}];
  approve = flag.checked = true; await start.onclick();
  assert.equal(prompts, 2);
  assert.equal(calls.at(-1).action, "start");
  assert.equal(calls.at(-1).geminiToken, "consent");
  assert.equal(calls.at(-1).gemini, true);
  assert.equal(calls.at(-1).scriptText, "Hi");
  assert.equal(calls.at(-1).allowScript, true);
  assert.match(body.innerHTML, /data-time="0.25"/);
  assert.match(body.innerHTML, /Missing &lt;img> · Без таймкода/);
  assert.match(body.innerHTML, /data-time="0.3"/);
  assert.match(body.innerHTML, /&lt;img> Listen/);
  assert.doesNotMatch(body.innerHTML, /<script>|<img>/);
})().catch(err => {console.error(err); process.exitCode = 1;});
"""
        subprocess.run(["node", "-e", script, str(frontend)], check=True)

    def test_background_review_reuses_matching_export_and_blocks_duplicates(self):
        self.session.last_full_export = (self.project, self.root/"example.mp4")
        event = threading.Event()
        seen = []

        def fake(video, folder, **kwargs):
            seen.append(video)
            event.wait(5)
            folder.mkdir()
            for file in ("review.html", "review.json"):
                (folder/file).write_text("ok")
            return {"repair": None}

        with patch.object(review.film_review, "review", fake), patch.object(review.timeline, "render") as renderer:
            self.assertEqual(self.call("start")["state"], "running")
            try:
                with self.assertRaises(ValueError):
                    self.call("start")
            finally:
                event.set()
            result = self.result()
            self.assertEqual(seen, [self.root/"example.mp4"])
            self.assertEqual(renderer.call_count, 0)
            self.assertEqual(result["state"], "done")
            self.assertNotIn("fixed", result["links"])
