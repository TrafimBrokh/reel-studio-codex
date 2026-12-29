"""Loopback requests with synthetic images. Keep the render worker paused."""
import io
import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import test_video_api as api


class VideoBatch(unittest.TestCase):
    call = api.VideoAPI.call

    def setUp(self):
        api.VideoAPI.setUp(self)
        worker = patch.object(self.server.worker, "submit")
        self.addCleanup(worker.stop)
        self.submit = worker.start()
        self.source = self.upload("blue")
        self.data = {"media": [self.source], "prompt": "Square, 1 second", "size": "160x160"}

    def upload(self, color):
        raw = io.BytesIO()
        Image.new("RGB", (96, 96), color).save(raw, "PNG")
        status, result = self.call("/v1/media", raw.getvalue(), "image/png")
        self.assertEqual(status, 201)
        return result["id"]

    def test_scoped_recut_and_reference_blend(self):
        refs = [self.upload("red") for _ in range(5)]
        # Decode reference frames outside the fixture client's short HTTP timeout.
        batch = self.server.create(dict(self.data, references=refs, variants=20, scope=["cut"], seed=71))
        jobs = batch["jobs"]
        self.assertEqual(len(set(j["id"] for j in jobs)), 20)
        self.assertEqual(self.submit.call_count, 20)
        durations = set()
        for job in jobs:
            status, edit = self.call(job["project"])
            self.assertEqual(status, 200)
            self.assertEqual((edit["width"], edit["height"]), (160, 160))
            self.assertEqual(edit["clips"][0]["effect"], "warm")
            self.assertIn(self.source, edit["clips"][0]["path"])
            durations.add(edit["clips"][0]["duration"])
        self.assertGreater(len(durations), 1)

    def test_manual_versions_and_scope(self):
        intro = self.upload("green")
        variants = [{"name": "A", "hook": "Hello"}, {"name": "B", "intro": intro}]
        status, batch = self.call("/v1/videos", dict(self.data, variants=variants))
        self.assertEqual(status, 202, batch)
        a, b = [self.call(job["project"])[1] for job in batch["jobs"]]
        self.assertEqual(a["clips"][-1]["text"], "Hello")
        self.assertIn(intro, b["clips"][-1]["path"])
        self.assertEqual(b["clips"][0]["at"], 2)
        status, batch = self.call("/v1/videos", dict(self.data, variants=4, scope=["look"]))
        self.assertEqual(status, 202, batch)
        clips = [self.call(job["project"])[1]["clips"][0] for job in batch["jobs"]]
        self.assertEqual({clip["duration"] for clip in clips}, {1})
        self.assertEqual(len({clip["effect"] for clip in clips}), 4)

    def test_bad_batch_is_atomic(self):
        for bad in [{"variants": i} for i in (0, 21, [], True, None)] + [
            {"variants": [{"name": "A"}, {"name": "B", "intro": "../outside"}]},
            {"variants": [{"name": "A"}, {"name": "A"}]},
            {"scope": ["size"]}, {"variants": 2, "scope": ["text"]},
            {"references": [self.source]}, {"references": ["x"] * 6},
        ]:
            self.assertEqual(self.call("/v1/videos", dict(self.data, **bad))[0], 400, bad)
        self.assertFalse(self.server.jobs)
        self.assertFalse(list(self.root.glob("*.json")))
        self.submit.assert_not_called()

    def test_spec_links(self):
        schema = json.loads((api.SKILL / "references/video.openapi.json").read_text())
        for ref in re.findall(r'"\$ref": "(.*?)"', json.dumps(schema)):
            current = schema
            for key in ref[2:].split("/"):
                current = current[key]

    def test_revision_and_history(self):
        jobs = self.call("/v1/videos", dict(self.data, variants=3))[1]["jobs"]
        ids = [job["id"] for job in jobs[:2]]
        added = self.upload("pink")
        body = {"ids": ids, "instruction": 'append media\ntitle "Hello"', "media": [added]}
        endpoint = "/v1/videos/revisions"
        for selection, expected in (([], 400), (ids * 2, 400), (ids + ["0"*32], 404)):
            self.assertEqual(self.call(endpoint, dict(body, ids=selection))[0], expected)
        self.assertEqual(self.submit.call_count, 3)
        status, changes = self.call(endpoint, body)
        self.assertEqual(status, 202, changes)
        self.assertEqual([j["parent"] for j in changes["jobs"]], ids)
        for job in changes["jobs"]:
            clips = self.call(job["project"])[1]["clips"]
            self.assertIn(added, clips[-2]["path"])
            self.assertEqual(clips[-1]["text"], "Hello")
            history = self.call("/v1/videos/" + job["id"] + "/history")[1]["jobs"]
            self.assertEqual([e["media"] for e in history], [[self.source], [self.source, added]])
        for job in jobs:
            self.assertEqual(len(self.call(job["project"])[1]["clips"]), 1)

    def test_new_export(self):
        job = self.call("/v1/videos", self.data)[1]
        path = "/v1/videos/exports"
        data = {"ids": [job["id"]]}
        for extra in ({}, {"size": "91x99"}, {"format": "invalid"}, {"prompt": "wait"}):
            self.assertEqual(self.call(path, dict(data, **extra))[0], 400)
        status, response = self.call(path, dict(data, size="320x320", format="webm"))
        self.assertEqual(status, 202, response)
        child = response["jobs"][0]
        self.assertEqual((child["parent"], child["format"]), (job["id"], "webm"))
        self.assertEqual(self.call(child["project"])[1]["height"], 320)
        self.assertEqual(self.call(job["project"])[1]["height"], 160)

    def test_api_capacity(self):
        prompt = "30 minutes " + "x" * 7989
        inputs = [self.source] * 200
        data = {"media": inputs, "prompt": prompt}
        job = self.server.create(data)
        edit = self.server.projects[job["id"]][0]
        self.assertEqual(len(edit["clips"]), 200)
        self.assertAlmostEqual(sum(c["duration"] for c in edit["clips"]), 1800)
        for extra in ({"media": inputs + inputs[:1]}, {"prompt": "31 minutes"}, {"prompt": prompt + "x"}):
            self.assertEqual(self.call("/v1/videos", dict(data, **extra))[0], 400)
        with patch("project.media_info", return_value={"duration": 5400, "kind": "video"}):
            files = (self.server.media[self.source],) * 2
            self.server.limits(files)
            with self.assertRaises(ValueError):
                self.server.limits(files, files[:1])

    def test_multipart(self):
        import multipart_upload
        import os
        source = self.root / "new image.png"
        source.write_bytes(api.frame())
        with patch.dict(os.environ, REEL_API_TOKEN=self.token):
            result = multipart_upload.send(source, self.server.server_port)
        self.assertEqual(self.server.media[result["id"]].read_bytes(), source.read_bytes())
        endpoint = "/v1/uploads"
        body = {"filename": "file.mov", "size": 10 * 1024**3}
        self.assertEqual(self.call(endpoint, dict(body, size=body["size"] + 1))[0], 413)
        start = self.call(endpoint, body)[1]
        path = endpoint + "/" + start["upload_id"]
        self.assertEqual(self.call(path)[1], start)
        self.assertEqual(self.call(path + "/complete", {})[0], 409)
        self.assertTrue(self.call(path + "/abort", {})[1]["aborted"])
        self.assertEqual(self.call(path)[0], 404)
        path = endpoint + "/" + self.call(endpoint, dict(body, size=3))[1]["upload_id"]
        for chunk, code in ((b"abc", 200), (b"abc", 200), (b"bad", 409)):
            self.assertEqual(self.call(path + "/parts/1", chunk, "application/octet-stream")[0], code)
        self.assertEqual(self.call(path + "/complete", {})[0], 400)
        self.assertFalse(list((self.root / "parts").iterdir()))

    def test_import_links(self):
        def fetch(url, folder, *, allowed_hosts):
            self.assertEqual(allowed_hosts, ("files.example.org",))
            path = folder / "test.png"
            path.write_bytes(api.frame())
            return [path]

        body = {"url": "https://files.example.org/test.png"}
        with patch("stream_import.fetch_source", side_effect=fetch) as fetcher:
            self.assertEqual(self.call("/v1/media/import", body)[0], 403)
            fetcher.assert_not_called()
            self.server.import_hosts = ("files.example.org",)
            status, data = self.call("/v1/media/import", body)
            self.assertEqual(status, 201, data)
            self.assertEqual(self.server.media[data["media"][0]].read_bytes(), api.frame())
            self.assertFalse(fetcher.call_args.args[1].exists())

    def test_api_retry(self):
        path = "/v1/videos"
        headers = {"Idempotency-Key": "local.1"}
        body = dict(self.data, variants=2)
        response = self.call(path, body, headers=headers)
        self.assertEqual(response[0], 202)
        self.assertEqual(self.call(path, body, headers=headers), response)
        self.assertEqual(self.call(path, self.data, headers=headers)[0], 409)
        self.assertEqual(self.call(path, self.data, headers={"Idempotency-Key": "no space"})[0], 400)
        self.assertEqual(self.submit.call_count, 2)

    def test_api_notification(self):
        import secrets
        import time

        server = api.video_api.VideoServer
        with self.assertRaises(ValueError):
            server(self.root / "bad", self.token, webhook_url="https://example.org/hook",
                   webhook_secret=self.token)
        job = self.server.create(self.data)
        with patch("api_notifications.Receiver.send") as send, patch("timeline.render"):
            configured = server(self.root / "hooks", self.token, webhook_url="https://example.org/hook",
                                webhook_secret=secrets.token_urlsafe(32))
            with configured, patch.object(self.server, "ops", configured.ops):
                self.server.render(job["id"], "mp4")
                for _ in range(100):
                    poll = self.call("/v1/videos/" + job["id"])[1]
                    if poll["notification"] == "sent":
                        break
                    time.sleep(.02)
                self.assertEqual(poll["notification"], "sent")
                self.assertEqual(poll["notificationAttempts"], 1)
                send.assert_called_once_with(dict(id=job["id"], state="done", format="mp4"))

    def test_api_budget(self):
        job = self.server.create(self.data)
        endpoint = "/v1/videos/" + job["id"] + "/budget"
        data = {"reservation": "example", "cents": 52}
        self.assertEqual(self.call(endpoint, data)[0], 409)
        self.assertEqual(self.call(endpoint)[0], 404)
        with api.video_api.VideoServer(self.root / "capped", self.token, max_spend_cents=100) as other:
            with patch.object(self.server, "ops", other.ops):
                self.assertTrue(self.call(endpoint, data)[1]["created"])
                self.assertFalse(self.call(endpoint, data)[1]["created"])
                self.assertEqual(self.call(endpoint, dict(data, reservation="two"))[0], 409)
                self.assertEqual(self.call("/v1/budget")[1]["remainingCents"], 48)

    def test_api_report(self):
        body = dict(self.data, prompt="Square, 1 second, ocean view", size="160x320")
        status, job = self.call("/v1/videos", body)
        self.assertEqual(status, 202)
        self.assertIn("aspect", job["report"]["unmet"])
        self.assertIn("manualReview", job["report"]["unknown"])
        with patch("timeline.render"), patch("brief_report._probe", return_value={
                "size": [160, 320], "seconds": 1, "fps": 30, "audio": False, "format": "mp4"}):
            self.server.render(job["id"], "mp4")
        report = self.call("/v1/videos/" + job["id"])[1]["report"]
        self.assertIn("export.aspect", report["unmet"])
        self.assertIn("export.size", [c["field"] for c in report["checks"]])

    def test_half_hour_batch(self):
        data = dict(self.data, prompt="30 minutes", variants=20, scope=["cut"])
        status, response = self.call("/v1/videos", data)
        self.assertEqual(status, 202, response)
        self.assertEqual(self.submit.call_count, 20)
        ends = []
        for job in response["jobs"]:
            edit = self.call(job["project"])[1]
            fps = edit["fps"]
            end = max(round((c["at"] + c["duration"]) * fps) for c in edit["clips"])
            self.assertLessEqual(end, 1800 * fps)
            ends.append(end)
        self.assertEqual(ends[11], 1800 * fps)
        self.assertEqual(ends[15], 1800 * fps)
        self.assertLess(min(ends), max(ends))
        # Explicit extra footage should still fail rather than be silently retimed.
        manual = dict(self.data, prompt="30 minutes", variants=[{"name": "Too long", "intro": self.source}])
        self.assertEqual(self.call("/v1/videos", manual)[0], 400)

    def test_retime_overflow_layers(self):
        # Check frame mapping without decoding a half-hour source.
        auto = dict(fps=25, markers=[{"at": 2000, "label": "End"}], clips=[
            dict(id="picture", kind="video", at=0, duration=2000, track=0,
                 keyframes=[{"t": 2000, "scale": 1.1}]),
            dict(id="sound", kind="audio", at=0, duration=2000, track=1),
            dict(id="end", kind="text", at=1990, duration=10, track=2, text="End"),
        ])
        base = dict(fps=25, clips=[dict(id="original", kind="image", at=0, duration=1800)])
        fitted = api.video_api.bounded_recut(auto, base)
        picture, sound, text = fitted["clips"]
        for clip in (picture, sound):
            self.assertEqual(clip["duration"], 1800)
            self.assertAlmostEqual(clip["speed"] * clip["duration"], 2000)
        self.assertEqual(picture["keyframes"][-1]["t"], 1800)
        self.assertEqual(text["at"] + text["duration"], 1800)
        self.assertEqual(fitted["markers"][0]["at"], 1800)
        auto["clips"][0]["speed"] = 4
        fallback = api.video_api.bounded_recut(auto, base)
        self.assertEqual(fallback, base)
        self.assertIsNot(fallback["clips"], base["clips"])
