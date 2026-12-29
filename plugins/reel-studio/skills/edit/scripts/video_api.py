"""Create editable videos from uploaded media and RU/EN briefs on loopback."""
import argparse
import copy
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path

import api_ops
import brief_report
import director
import markup
import multipart_upload
import project
import render_api
import timeline
import variations
from captions import read_srt
from reel import dimensions

MIB = 1024 * 1024
MAX_UPLOADS = 512
MAX_INPUTS = 200
MAX_VIDEO = 3 * 3600
MAX_OUTPUT = 30 * 60
MAX_CLIPS = 512
TYPES = {
    "video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm",
    "image/png": "png", "image/jpeg": "jpg", "audio/wav": "wav",
    "audio/mpeg": "mp3", "audio/mp4": "m4a", "application/x-subrip": "srt",
}
UPLOAD = re.compile(r"/v1/uploads/([0-9a-f]{32})(?:/(complete|abort|parts/([1-9][0-9]{0,3})))?")
RESOURCE = re.compile(r"/v1/videos/([0-9a-f]{32})(/project|/result|/revisions|/history|/budget)?")


class Rejected(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def inspect_upload(path):
    if path.suffix == ".srt":
        if any(i > 512 or not text or len(text) > 2000
               for i, (_, _, text) in enumerate(read_srt(path), 1)):
            raise ValueError()
        return
    # Reject playlists, manifests and disguised text before any media decoding.
    with path.open("rb") as stream:
        head = stream.read(12)
    ext = path.suffix[1:]
    if not {
        "mp4": head[4:8] == b"ftyp", "mov": head[4:8] in (b"ftyp", b"moov", b"mdat"),
        "m4a": head[4:8] == b"ftyp", "webm": head.startswith(b"\x1aE\xdf\xa3"),
        "png": head.startswith(b"\x89PNG\r\n\x1a\n"), "jpg": head.startswith(b"\xff\xd8\xff"),
        "wav": head.startswith(b"RIFF") and head[8:] == b"WAVE",
        "mp3": head.startswith(b"ID3") or int.from_bytes(head[:2], "big") & 0xffe0 == 0xffe0,
    }[ext]:
        raise ValueError()
    info = project.media_info(path)  # ffprobe with file-only protocol and demuxer allowlists.
    if info["duration"] > MAX_VIDEO or max(info["width"], info["height"]) > 8192:
        raise ValueError()


def resize(edit, size):
    if not re.fullmatch("[0-9]{2,4}x[0-9]{2,4}", project.string(size, 9, "size")):
        raise ValueError()
    w, h = dimensions({}, size)
    factor = min(w / edit["width"], h / edit["height"])
    for clip in edit["clips"]:
        if clip["kind"] == "text":
            clip["fontSize"] = min(1200, max(1, round(clip.get("fontSize", 64) * factor)))
    edit.update(width=w, height=h)


def bounded_recut(edit, base):
    """Fit a generated edit to the API envelope without dropping its final shots."""
    fps = edit.get("fps", 30)
    limit = MAX_OUTPUT * fps
    end = variations._end_frame(edit["clips"], fps)
    if len(edit["clips"]) <= MAX_CLIPS:
        if end <= limit:
            return edit
        # Apply the same frame mapping to pictures, titles, cues, audio and markers.
        spans = [(c, round(c["at"] * fps), round((c["at"] + c["duration"]) * fps))
                 for c in edit["clips"]]
        fitted = variations._recut(edit, spans, [(0, end, end / limit)], fps)
        if variations._end_frame(fitted["clips"], fps) <= limit:
            return fitted
    # The recutter refuses to erase one-frame cues or exceed source speed limits.
    # Retain this variant's look and size below, with the original timing.
    return copy.deepcopy(base)


def auto_versions(base, count, scope, seed):
    """Apply just the requested dimensions of the automatic recut."""
    if (not isinstance(scope, list) or not scope or len(set(scope)) != len(scope)
            or set(scope) - {"cut", "look", "size"}):
        raise ValueError()
    originals = {c["id"]: c for c in base["clips"]}
    for index, auto in enumerate(variations.automatic(base, count, seed), 1):
        edit = bounded_recut(auto, base) if "cut" in scope else copy.deepcopy(base)
        look = next((c["effect"] for c in auto["clips"]
                     if c["kind"] in ("video", "image") and c.get("effect") != "blur"), None)
        for clip in edit["clips"]:
            # A recut can split shot-1 into shot-1 and shot-1-2.
            key = clip["id"]
            original = originals[key if key in originals else key.rsplit("-", 1)[0]]
            if clip["kind"] in ("video", "image") and clip.get("effect") != "blur":
                clip["effect"] = look if "look" in scope and look else original.get("effect", "none")
            elif clip["kind"] == "text":
                clip["fontSize"] = original.get("fontSize", 64)
        canvas = (auto["width"], auto["height"]) if "size" in scope else (base["width"], base["height"])
        edit.update(width=base["width"], height=base["height"])
        resize(edit, f"{canvas[0]}x{canvas[1]}")
        edit["name"] = f"Variant {index:02}"
        yield edit


class VideoServer(ThreadingHTTPServer):
    def __init__(self, output, token, port=0, *, model="", import_hosts=(),
                 webhook_url=None, webhook_secret=None, max_spend_cents=0):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", token):
            raise ValueError("Set REEL_API_TOKEN to a random URL-safe token of 32 to 128 characters")
        self.authorization = ("Bearer " + token).encode()
        self.model = model
        self.import_hosts = tuple(import_hosts)
        root = Path(output).expanduser()
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.root = root.resolve()
        (self.root / "media").mkdir()
        self.uploads = multipart_upload.UploadStore(self.root / "parts")
        if webhook_url is not None and webhook_secret == token:
            raise ValueError("Use an independent webhook signing secret")
        self.ops = api_ops.ApiOps(self.root, webhook_url=webhook_url, webhook_secret=webhook_secret,
                                  max_spend_cents=max_spend_cents)
        self.media = {}
        self.jobs = {}
        self.projects = {}
        self.briefs = {}
        self.lock = threading.Lock()
        self.ingest = threading.BoundedSemaphore(2)
        self.worker = ThreadPoolExecutor(max_workers=1)
        super().__init__(("127.0.0.1", port), VideoHandler)

    def server_close(self):
        super().server_close()
        self.worker.shutdown(wait=True)
        self.ops.close()

    def upload(self, stream, length, ext):
        key = secrets.token_hex(16)
        path = self.root / "media" / (key + "." + ext)
        if path.parent.is_symlink() or self.root.is_symlink():
            raise ValueError()
        with path.open("xb") as target:
            try:
                while length:
                    chunk = stream.read(min(length, MIB))
                    if not chunk:
                        raise ValueError()
                    target.write(chunk)
                    length -= len(chunk)
                target.flush()
                inspect_upload(path)
                with self.lock:
                    if len(self.media) >= MAX_UPLOADS:
                        raise Rejected(429, "Upload limit reached")
                    self.media[key] = path
            except Exception:
                path.unlink(missing_ok=True)
                raise
        return {"id": key}

    def register(self, staged):
        """Link verified, private staged files into media. Caller removes staging."""
        target = self.root / "media"
        self.check_media(staged)
        if not staged or target.is_symlink():
            raise ValueError()
        for path in staged:
            if path.suffix[1:] not in TYPES.values():
                raise ValueError()
            inspect_upload(path)
        added = {}
        with self.lock:
            if len(self.media) + len(staged) > MAX_UPLOADS:
                raise Rejected(429, "Upload limit reached")
            try:
                for path in staged:
                    key = secrets.token_hex(16)
                    dest = target / (key + path.suffix)
                    os.link(path, dest)
                    added[key] = dest
            except Exception:
                for path in added.values():
                    path.unlink(missing_ok=True)
                raise
            self.media.update(added)
        return list(added)

    def import_media(self, data):
        import stream_import
        if not self.import_hosts:
            raise Rejected(403, "Link imports disabled")
        if not isinstance(data, dict) or set(data) != {"url"}:
            raise ValueError()
        url = project.string(data["url"], 8192, "url")
        if self.root.is_symlink():
            raise ValueError()
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            folder = Path(tmp)
            files = stream_import.fetch_source(url, folder, allowed_hosts=self.import_hosts)
            if any(path.parent != folder for path in files):
                raise ValueError()
            return {"media": self.register(files)}

    def select(self, ids, maximum, minimum=0):
        if not isinstance(ids, list) or not minimum <= len(ids) <= maximum:
            raise ValueError()
        with self.lock:
            files = tuple(self.media[i] for i in ids)
        self.check_media(files)
        return files

    @staticmethod
    def limits(files, refs=()):
        if len(files) > MAX_INPUTS:
            raise ValueError()
        infos = (project.media_info(p) for p in files + refs if p.suffix != ".srt")
        if sum(item["duration"] for item in infos if item["kind"] == "video") > MAX_VIDEO + 1e-9:
            raise ValueError()

    def references(self, data, files):
        refs = self.select(data.get("references", []), 5)
        if set(refs) & set(files) or len(set(refs)) != len(refs):
            raise ValueError()
        self.limits(files, refs)
        return refs

    def create(self, data, parent=None):
        if not isinstance(data, dict):
            raise ValueError()
        if parent:
            if set(data) != {"notes"}:
                raise ValueError()
            with self.lock:
                if parent not in self.projects:
                    raise Rejected(404, "Unknown video")
                original, files = self.projects[parent]
                fmt = self.jobs[parent]["format"]
            self.check_media(files)
            edit = markup.revise(original, data["notes"])
            return self.enqueue([self.prepare(edit, files, fmt, parent)])[0]

        if set(data) - {"media", "prompt", "size", "format", "references", "variants", "scope", "seed"}:
            raise ValueError()
        files = self.select(data["media"], MAX_INPUTS, 1)
        refs = self.references(data, files)
        fmt = data.get("format", "mp4")
        prompt = project.string(data["prompt"], 8000, "prompt")
        edit = director.plan(prompt, list(files), model=self.model)
        if "size" in data:
            resize(edit, data["size"])
        if refs:
            from revise_project import match_reference
            match_reference(edit, refs, allowed_sources=set(files + refs))

        def plan(variant, extra=()):
            return self.prepare(variant, files + extra, fmt, prompt=prompt, size=data.get("size"))

        specs = data.get("variants")
        plans = []
        if type(specs) is int:
            default = ["cut"] + ([] if refs else ["look"]) + ([] if "size" in data else ["size"])
            scope = data.get("scope", default)
            for variant in auto_versions(edit, specs, scope, data.get("seed", 0)):
                plans.append(plan(variant))
        elif "scope" in data or "seed" in data:
            raise ValueError()
        elif "variants" in data:
            if not isinstance(specs, list) or not 1 <= len(specs) <= 20:
                raise ValueError()
            names = set()
            for item in specs:
                if not isinstance(item, dict):
                    raise ValueError()
                spec = item.copy()
                extra = ()
                for role in ("intro", "outro"):
                    if role in spec:
                        source, = self.select([spec[role]], 1)
                        if source in refs:
                            raise ValueError()
                        extra += (source,)
                        spec[role] = str(source)
                self.limits(files + extra, refs)
                variant = variations._variation(edit, spec, self.root, 2)
                if variant["name"] in names:
                    raise ValueError()
                names.add(variant["name"])
                plans.append(plan(variant, extra))
        else:
            return self.enqueue([plan(edit)])[0]
        return {"jobs": self.enqueue(plans)}

    def batch(self, data, export=False):
        from revise_project import revise
        fields = {"size", "format"} if export else {"instruction", "media", "references"}
        if not isinstance(data, dict) or set(data) - fields - {"ids"} or not fields.intersection(data):
            raise ValueError()
        ids = data["ids"]
        if not isinstance(ids, list) or not 1 <= len(ids) <= 20 or len(ids) != len(set(ids)):
            raise ValueError()
        with self.lock:
            if any(key not in self.jobs for key in ids):
                raise Rejected(404, "Unknown video")
            parents = [(key, *self.projects[key], self.jobs[key]["format"]) for key in ids]
        additions = self.select(data.get("media", []), MAX_INPUTS)
        plans = []
        for key, original, files, fmt in parents:
            self.check_media(files)
            if export:
                edit = copy.deepcopy(original)
                if "size" in data:
                    resize(edit, data["size"])
                fmt = data.get("format", fmt)
            else:
                files = tuple(dict.fromkeys(files + additions))
                refs = self.references(data, files)
                edit = revise(original, data["instruction"], media=additions, references=refs,
                              allowed_sources=set(files + refs))
            plans.append(self.prepare(edit, files, fmt, key, size=data.get("size")))
        return {"jobs": self.enqueue(plans)}

    def history(self, key):
        chain = []
        with self.lock:
            while key:
                if key not in self.jobs:
                    raise Rejected(404, "Unknown video")
                job = self.jobs[key]
                sources = self.projects[key][1]
                chain.append(dict(job, media=[p.stem for p in sources]))
                key = job.get("parent")
        return {"jobs": chain[::-1]}

    @staticmethod
    def report(brief, edit, files, fmt, output=None):
        prompt, size = brief
        try:
            return brief_report.build_report(prompt, edit, output, media=files, size=size, format=fmt)
        except Exception:
            # An optional audit failure must neither hide an export nor expose paths.
            return dict(status="unknown", checks=[], assumptions=["Review the result manually."],
                        unmet=[], unknown=["audit"])

    def prepare(self, edit, files, fmt, parent=None, *, prompt=None, size=None):
        if fmt not in ("mp4", "webm"):
            raise ValueError()
        # Only selected, server-owned absolute media filenames may enter validation.
        allowed = {str(file) for file in files if file.suffix != ".srt"}
        for clip in edit["clips"]:
            if clip["kind"] != "text" and clip["path"] not in allowed:
                raise ValueError()
        edit = project.validate(edit, self.root)
        if (len(edit["clips"]) > MAX_CLIPS or
                max(c["at"] + c["duration"] for c in edit["clips"]) > MAX_OUTPUT + 1e-9):
            raise ValueError()
        key = secrets.token_hex(16)
        job = dict(id=key, state="queued", format=fmt, progress=0, project=f"/v1/videos/{key}/project",
                   name=edit["name"])
        if parent:
            job["parent"] = parent
            prompt, prior_size = self.briefs[parent]
            size = size or prior_size
        job["report"] = self.report((prompt, size), edit, files, fmt)
        saved = json.dumps(project.portable(edit, self.root), ensure_ascii=False, indent=2)
        return job, edit, files, saved, (prompt, size)

    def enqueue(self, plans):
        """Reserve an entire batch together. Never queue a partial set on bad input."""
        with self.lock:
            busy = sum(j["state"] in ("queued", "running") for j in self.jobs.values())
            if busy + len(plans) > 40 or len(self.jobs) + len(plans) > 128:
                raise Rejected(429, "Queue or session capacity reached")
            if self.root.is_symlink():
                raise ValueError()
            written = []
            try:
                for job, _, _, saved, _ in plans:
                    path = self.root / (job["id"] + ".json")
                    with path.open("x", encoding="utf-8") as handle:
                        written.append(path)
                        handle.write(saved)
            except Exception:
                for path in written:
                    path.unlink(missing_ok=True)
                raise
            for job, edit, files, _, brief in plans:
                key = job["id"]
                self.briefs[key] = brief
                self.projects[key] = edit, files
                self.jobs[key] = job
                self.worker.submit(self.render, key, job["format"])
            return [job.copy() for job, *_ in plans]

    def check_media(self, files):
        if any(p.is_symlink() or p.parent.is_symlink() or self.root.is_symlink()
               or not p.is_file() for p in files):
            raise ValueError("An uploaded source is missing or no longer a regular session file")

    def update(self, key, **values):
        with self.lock:
            self.jobs[key].update(values)

    def render(self, key, fmt):
        self.update(key, state="running")
        try:
            edit, files = self.projects[key]
            self.check_media(files)
            timeline.render(copy.deepcopy(edit), self.root, self.root / key, fmt=fmt,
                            progress=lambda p: self.update(key, progress=round(p, 3)))
        except Exception as error:
            try:
                with (self.root / (key + ".log")).open("x", encoding="utf-8") as handle:
                    handle.write(str(error))
            except OSError:
                pass
            self.update(key, state="error")
        else:
            output = self.root / key / ("export." + fmt)
            report = self.report(self.briefs[key], edit, files, fmt, output)
            self.update(key, state="done", progress=1, result=f"/v1/videos/{key}/result", report=report)
        self.ops.finished(self.jobs[key].copy())


class VideoHandler(render_api.Handler):
    def length(self, maximum):
        lengths = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                or not re.fullmatch("[0-9]{1,10}", lengths[0]) or int(lengths[0]) < 1):
            raise Rejected(400, "Expected a fixed positive Content-Length")
        if int(lengths[0]) > maximum:
            raise Rejected(413, "Request too large")
        return int(lengths[0])

    def post(self, parent, upload):
        kind = self.headers.get_content_type()
        if len(self.headers.get_all("Content-Type", [])) != 1:
            raise Rejected(415, "Expected one Content-Type")
        if self.path == "/v1/media":
            if kind not in TYPES:
                raise Rejected(415, "Unsupported media type")
            length = self.length(MIB if TYPES[kind] == "srt" else 512 * MIB)
            return self.reply(201, self.server.upload(self.rfile, length, TYPES[kind]))
        store = self.server.uploads
        if upload and upload[3]:
            if kind != "application/octet-stream":
                raise Rejected(415, "Expected binary part")
            hashes = self.headers.get_all("X-Part-SHA256", [])
            if len(hashes) > 1:
                raise ValueError()
            length = self.length(multipart_upload.PART_SIZE)
            return self.reply(200, store.put(upload[1], int(upload[3]), self.rfile, length,
                                             hashes[0] if hashes else None))
        if kind != "application/json":
            raise Rejected(415, "Expected JSON")
        length = self.length(9 * MIB if parent else 256 * 1024)
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError()
        data = json.loads(raw.decode("utf-8"))
        if self.path == "/v1/media/import":
            return self.reply(201, self.server.import_media(data))
        if self.path == "/v1/uploads":
            if not isinstance(data, dict) or set(data) - {"filename", "size", "sha256"}:
                raise ValueError()
            return self.reply(201, store.create(data["filename"], data["size"], data.get("sha256")))
        if upload:
            if data != {}:
                raise ValueError()
            if upload[2] == "abort":
                return self.reply(200, store.abort(upload[1]))
            path = store.complete(upload[1])
            try:
                media, = self.server.register([path])
            finally:
                path.unlink(missing_ok=True)
            return self.reply(201, {"id": media})
        if parent and self.path.endswith("/budget"):
            with self.server.lock:
                if parent not in self.server.jobs:
                    raise Rejected(404, "Unknown video")
            return self.reply(200, self.server.ops.budget.reserve(parent, data))
        keys = self.headers.get_all("Idempotency-Key", [])
        if len(keys) > 1:
            raise ValueError()

        def create():
            if self.path in ("/v1/videos/revisions", "/v1/videos/exports"):
                return self.server.batch(data, export=self.path.endswith("/exports"))
            return self.server.create(data, parent)

        receipt = self.server.ops.submit(keys[0] if keys else None, self.path, data, create)
        self.reply(202, receipt)

    def get(self, key, part):
        server = self.server
        if part == "/history":
            return self.reply(200, server.history(key))
        with server.lock:
            if key not in server.jobs:
                raise Rejected(404, "Unknown video")
            job = server.jobs[key].copy()
            edit, files = server.projects[key]
        if part is None:
            return self.reply(200, server.ops.describe(job))
        if part == "/project":
            server.check_media(files)
            return self.reply(200, project.portable(edit, server.root))
        if job["state"] != "done":
            raise Rejected(409, "No completed export")
        path = server.root / key / ("export." + job["format"])
        if server.root.is_symlink() or path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            raise Rejected(404, "Missing export")
        with path.open("rb") as stream:
            self.headers_for(200, "video/" + job["format"], os.fstat(stream.fileno()).st_size)
            shutil.copyfileobj(stream, self.wfile)

    def route(self):
        server = self.server
        hosts = (f"127.0.0.1:{server.server_port}", f"localhost:{server.server_port}")
        if (len(self.headers.get_all("Host", [])) != 1 or self.headers["Host"] not in hosts
                or "Origin" in self.headers):
            return self.reply(403, {"error": "Use a local API client"})
        credentials = self.headers.get_all("Authorization", [])
        if len(credentials) != 1 or not secrets.compare_digest(
                credentials[0].encode("latin-1"), server.authorization):
            return self.reply(401, {"error": "Unauthorized"})
        match = RESOURCE.fullmatch(self.path)
        key, part = match.groups() if match else (None, None)
        try:
            if self.command == "GET" and self.path == "/v1/budget":
                return self.reply(200, server.ops.budget.status())
            upload = UPLOAD.fullmatch(self.path)
            if self.command == "GET" and upload and not upload[2]:
                return self.reply(200, server.uploads.status(upload[1]))
            posts = ("/v1/uploads", "/v1/media", "/v1/media/import",
                     "/v1/videos", "/v1/videos/revisions", "/v1/videos/exports")
            if self.command == "POST" and (self.path in posts or part in ("/revisions", "/budget")
                                           or upload and upload[2]):
                if not server.ingest.acquire(blocking=False):
                    raise Rejected(429, "Ingestion busy")
                try:
                    return self.post(key, upload)
                finally:
                    server.ingest.release()
            if self.command == "GET" and key and part not in ("/revisions", "/budget"):
                return self.get(key, part)
            raise Rejected(404, "Unknown resource")
        except api_ops.Conflict as error:
            self.reply(409, {"error": str(error)})
        except (Rejected, multipart_upload.UploadError) as error:
            self.reply(error.status, {"error": str(error)})
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            message = ("Invalid media or subtitle file" if self.path == "/v1/media" else
                       "Invalid markup notes or source" if part == "/revisions" else
                       "Invalid media selection or brief")
            self.reply(400, {"error": message})
        except (ConnectionError, TimeoutError):
            raise
        except Exception:
            self.reply(500, {"error": "Local processing failed"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New private session directory")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--offline", action="store_true", help="Ignore REEL_DIRECTOR_MODEL")
    parser.add_argument("--allow-import-host", action="append", default=[], metavar="HOST",
                        help="Allow link imports from this exact host, repeatable")
    parser.add_argument("--webhook", metavar="URL", help="Optional trusted HTTPS completion receiver")
    parser.add_argument("--max-spend-cents", type=int, default=0, help="Session generation cap in USD cents")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 to 65535")
    try:
        model = "" if args.offline else os.environ.get("REEL_DIRECTOR_MODEL", "")
        token = os.environ.pop("REEL_API_TOKEN", "")
        with VideoServer(args.out, token, args.port, model=model,
                         import_hosts=args.allow_import_host, webhook_url=args.webhook,
                         max_spend_cents=args.max_spend_cents,
                         webhook_secret=os.environ.pop("REEL_WEBHOOK_SECRET", None)) as server:
            print(f"http://127.0.0.1:{server.server_port}/v1", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
