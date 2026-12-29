"""Private library workflows using synthetic media and an in-memory Dropbox."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import media_library as lib


class Store:
    def __init__(self):
        self.files = {}
        self.calls = []
        self.pending = b""

    @contextlib.contextmanager
    def request(self, host, method, route, body=None, headers=None):
        self.calls.append(route)
        assert method == "POST"
        assert route.startswith("/2/files/")
        operation = route[len("/2/files/"):]
        if operation.startswith("list_folder"):
            params = json.loads(body)
            if operation == "list_folder":
                assert params["path"] == "/Test Folder"
                result = dict(entries=[], has_more=True, cursor="page")
            else:
                assert params["cursor"] == "page"
                result = dict(entries=[self.info(k) for k in self.files], has_more=False)
        else:
            assert host == "content.dropboxapi.com"
            args = json.loads(headers["Dropbox-API-Arg"])
            if operation == "download":
                yield io.BytesIO(self.files[args["path"]])
                return
            if operation == "upload_session/start":
                self.pending = body
                result = dict(session_id="test")
            else:
                if operation.startswith("upload_session/"):
                    assert args["cursor"] == dict(session_id="test", offset=len(self.pending))
                    self.pending += body
                    if operation == "upload_session/append_v2":
                        yield io.BytesIO()
                        return
                    body = self.pending
                    args = args["commit"]
                target = args["path"]
                assert target not in self.files and target.startswith("/Test Folder/")
                assert args["mode"] == "add" and not args["autorename"] and args["strict_conflict"]
                self.files[target] = body
                result = self.info(target)
        yield io.BytesIO(json.dumps(result).encode())

    def info(self, key):
        data = self.files[key]
        return {".tag": "file", "name": Path(key).name, "size": len(data),
                "content_hash": lib.content_hash(io.BytesIO(data))}


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.library = self.work/"Shared Library"
        self.src = self.work/"private"/"Sample project.json"
        self.src.parent.mkdir()
        self.video = self.src.parent/"one take.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=96x96:d=1",
                        "-c:v", "libx264", str(self.video)], check=True)
        self.doc = dict(version=2, fps=25, name="private title", extra=dict(marker=1), clips=[
            dict(id="secret-id", kind="video", path=self.video.name, at=0, duration=.8, track=0),
            dict(id="text", kind="text", text="private caption", at=.2, duration=.5, track=1)])
        self.src.write_text(json.dumps(self.doc))
        self.store = Store()
        for module in (lib, lib.db):
            mock = patch.object(module, "request", self.store.request)
            mock.start()
            self.addCleanup(mock.stop)
        self.first = ["add", self.src, "--name", "Launch"]
        self.remote = ["--dropbox", "/Test Folder"]

    def cli(self, *args, root=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            lib.main(["--library", str(root or self.library), *map(str, args)])
        return json.loads(output.getvalue())

    def rejects(self, *args, root=None):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli(*args, root=root)

    def test_hash_empty_and_multiblock(self):
        chunk = b"x" * (4 * lib.MIB)
        h = hashlib.sha256
        self.assertEqual(lib.content_hash(io.BytesIO(chunk + b"z")),
                         h(h(chunk).digest() + h(b"z").digest()).hexdigest())
        with self.assertRaises(ValueError):
            lib.content_hash(io.BytesIO())

    def test_dedup_aliases_and_portable_relink(self):
        self.assertTrue(self.cli(*self.first)["preview"])
        self.assertFalse(self.library.exists())
        a = self.cli(*self.first, "--copy")
        self.assertEqual(a, self.cli(*self.first, "--copy"))
        raw = (self.library/(a["snapshot"] + ".json")).read_text()
        for hidden in ["private", "secret-id", str(self.work)]:
            self.assertNotIn(hidden, raw)
        self.video.rename(self.src.parent/"other.mp4")
        b = self.src.parent/"two.json"
        b.write_text(self.src.read_text().replace(self.video.name, "other.mp4"))
        self.cli("add", b, "--name", "Next", "--copy")
        row, = self.cli("list")
        self.assertEqual(row["aliases"], ["one take.mp4", "other.mp4"])
        self.assertEqual(len(row["projects"]), 2)
        self.assertEqual(self.cli("list", "--filter", "NEXT"), [row])
        self.assertEqual(self.cli("list", "--filter", "other.mp4"), [row])
        self.assertEqual(self.cli("list", "--filter", "absent"), [])
        self.assertEqual(len(list(self.library.glob("*.blob"))), 1)
        out = self.work/"recovered"
        args = ["--snapshot", a["snapshot"], "--out", out]
        self.rejects("relink", b, *args)
        self.assertFalse(out.exists())
        self.cli("relink", self.src, *args)
        restored = json.loads((out/"project.json").read_bytes())
        self.assertTrue((out/restored["clips"][0]["path"]).is_file())
        restored["clips"][0]["path"] = self.video.name
        self.assertEqual(restored, self.doc)
        self.assertEqual(json.loads(self.src.read_bytes()), self.doc)
        self.rejects("relink", self.src, *args)
        self.assertEqual(self.store.calls, [])

    def test_cross_project_scene_and_clip_search(self):
        folder = self.work/"scene index"
        folder.mkdir()
        for i, name in enumerate(("Kitchen", "Cafe")):
            vector = [0.] * 512
            vector[i] = 1.
            row = dict(id="s00001", path=os.path.relpath(self.video, folder), start=.1, end=.5,
                       description="Coffee" if i else "Tea", labels=["cup"], speech="hello", ocr="sale")
            other = dict(row, id="s00002", path="absent.mp4", description="excluded")
            (folder/"index.json").write_text(json.dumps(dict(version=1, scenes=[row, other])))
            (folder/"clip.json").write_text(json.dumps(dict(revision=lib.semantic.REVISION,
                vectors={"s00001": dict(image=lib.semantic.pack(vector))})))
            self.cli("add", self.src, "--name", name, "--index", folder, "--copy")
        self.assertEqual(len(self.cli("search", "чашка hello sale")), 2)
        self.assertEqual(self.cli("search", "кофе")[0]["project"], "Cafe")
        self.assertEqual(self.cli("search", "excluded"), [])
        with patch.object(lib.semantic, "models"), patch.object(lib.semantic, "text_encoder",
                                                               return_value=lambda query: vector):
            hits = self.cli("search", "pouring", "--semantic")
        self.assertEqual([h["project"] for h in hits], ["Cafe", "Kitchen"])
        self.assertNotIn("clip", hits[0])
        self.assertEqual(self.store.calls, [])

    def test_dropbox_roundtrip_paging_selective_pull_and_no_overwrite(self):
        snap = self.cli(*self.first, "--copy")["snapshot"]
        send = ["push", *self.remote, "--snapshot", snap]
        self.assertTrue(self.cli(*send)["preview"])
        self.assertTrue(self.cli("pull", *self.remote)["preview"])
        self.rejects(*send, "--allow-up")
        self.assertEqual(self.store.calls, [])
        with patch.object(lib.db, "CHUNK", 512):
            sent = self.cli(*send, "--allow-upload")
        self.assertIn("/2/files/upload_session/append_v2", self.store.calls)
        self.assertEqual(len(sent["uploaded"]), 2)
        self.assertEqual(sent["uploaded"][-1], snap+".json")
        self.assertEqual(self.cli(*send, "--allow-upload")["uploaded"], [])
        other = self.work/"other"
        receive = ["pull", *self.remote, "--allow-download"]
        self.assertEqual(self.cli(*receive, root=other)["downloaded"], [snap+".json"])
        row, = self.cli("list", root=other)
        self.assertFalse(row["local"])
        self.cli(*receive, "--snapshot", snap, root=other)
        self.assertTrue(self.cli("list", root=other)[0]["local"])
        get = ["get", row["asset"], "--out", self.work/"local copy.mp4"]
        self.cli(*get, root=other)
        self.assertEqual(get[-1].read_bytes(), self.video.read_bytes())
        self.rejects(*get, root=other)
        self.rejects("get", row["asset"], "--out", self.work/"unsafe.py")
        key = "/Test Folder/" + row["asset"] + ".blob"
        self.store.files[key] = b"bad"
        self.rejects(*send, "--allow-upload")
        self.rejects(*receive, "--snapshot", snap, root=self.work/"another")
        self.assertEqual(self.store.files[key], b"bad")

    def test_reject_bad_catalog_before_install(self):
        for raw in (b'{"version":1,"assets":{"../../asset":{}}}', b"[]" + b" " * lib.MIB):
            key = lib.content_hash(io.BytesIO(raw))
            self.store.files = {"/Test Folder/" + key + ".json": raw}
            self.rejects("pull", *self.remote, "--allow-download", "--max-mib", "1")
            self.assertFalse((self.library/(key + ".json")).exists())

    def test_corruption_and_bad_paths(self):
        snap = self.cli(*self.first, "--copy")["snapshot"]
        blob, = self.library.glob("*.blob")
        blob.unlink()
        blob.symlink_to(self.video)
        self.rejects("push", *self.remote, "--snapshot", snap, "--allow-upload")
        self.rejects("pull", *self.remote, "--snapshot", "../invalid", "--allow-download")
        blob.unlink()
        blob.write_bytes(b"bad")
        out = self.work/"copy.mp4"
        self.rejects("get", blob.stem, "--out", out)
        self.assertFalse(out.exists())
        self.assertEqual(self.store.calls, [])


if __name__ == "__main__":
    unittest.main()
