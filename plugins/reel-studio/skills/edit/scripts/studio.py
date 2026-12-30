"""Edit one Reel Studio project using a browser on the same Mac."""
import argparse
from collections import deque
import hashlib
import importlib
import json
import mimetypes
import os
import re
import secrets
import subprocess
import tempfile
import threading
import sys
import semantic
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import timeline
import tool_tasks
import versions
import sfx
from project import MEDIA, media_info, validate
from scenes import related, words, quotes, speech_ready

STATIC = Path(__file__).resolve().parents[1] / "assets" / "editor"
PAGES = {"": "index.html", "index.html": "index.html", "editor.js": "editor.js", "editor.css": "editor.css"}
# Only serve installed first-party tools. Projects cannot supply scripts.
PAGES["workbench.js"] = "workbench.js"
FRONTENDS = sorted("tools/" + p.name for p in (STATIC/"tools").glob("*.js")
                   if not p.is_symlink() and re.fullmatch(r"[a-z0-9_-]+[.]js", p.name))
PAGES.update({path: path for path in FRONTENDS})
TOOLS = {p.stem[5:]: p.stem for p in Path(__file__).parent.glob("tool_*.py")
         if not p.is_symlink() and re.fullmatch(r"tool_[a-z0-9_]+", p.stem)}
IMAGES = {"." + ext for ext, kind in MEDIA.items() if kind == "image"}
EXTENSIONS = {"." + ext for ext in MEDIA}
ENCODERS = threading.BoundedSemaphore(3)
MAX_JSON = 16 * 1024**2
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "media-src 'self' blob:; img-src 'self' data: blob:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def directory(path):
    if path.is_symlink():
        raise ValueError(f"Refusing a linked directory: {path.name}")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def copy_bytes(src, dest, length):
    while length:
        chunk = src.read(min(length, 256 * 1024))
        if not chunk:
            raise ValueError("Incomplete file")
        dest.write(chunk)
        length -= len(chunk)


def bounds(value, length):
    if value is None:
        return 0, length
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value.strip())
    if not match or not any(match.groups()):
        raise ValueError("Invalid byte range")
    start, last = match.groups()
    if start:
        a, b = int(start), min(length, int(last)+1) if last else length
    else:
        a, b = max(0, length-int(last)), length
    if a >= b:
        raise ValueError("Range outside file")
    return a, b


class Preview:
    """Lazily generate a browser proxy once, even when two ranges arrive together."""
    def __init__(self, src, dest, options):
        self.src, self.dest, self.options = src, dest, options
        self.lock = threading.Lock()

    def get(self):
        with self.lock:
            if not self.dest.exists():
                with ENCODERS, tempfile.TemporaryDirectory(dir=self.dest.parent) as temp:
                    target = Path(temp)/self.dest.name
                    result = subprocess.run(
                        ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
                         "-i", str(self.src)] + self.options + ["-map_metadata", "-1", str(target)],
                        stderr=subprocess.PIPE)
                    if result.returncode or not target.is_file() or not target.stat().st_size:
                        raise ValueError("Preview failed for " + self.src.name)
                    target.replace(self.dest)
            return self.dest


class Project:
    def __init__(self, path, cache, assets=(), index=None):
        self.path = path.expanduser().resolve(strict=True)
        if self.path.suffix.lower() != ".json" or self.path.stat().st_size > MAX_JSON:
            raise ValueError("Expected a Reel Studio project.json")
        self.root = self.path.parent
        self.raw = self.path.read_bytes()
        self.project = json.loads(self.raw)
        self.lock = threading.RLock()
        self.state = {"state": "idle", "progress": 0}
        self.cache = cache
        self.last_full_export = None
        self.semantic_index = None
        self.semantic_lock = threading.Lock()
        self.import_indices = {}
        self.scene_jobs = deque()
        self.proxy_jobs = deque()
        self.index_errors = []
        self.storage = directory(directory(self.root/".reel-studio") / self.path.name)
        self.assets, self.scenes, self.files = {}, [], {}
        for clip in self.project["clips"]:
            if clip.get("path"):
                self.add(clip["path"])
        normalized = self.check(self.project, allow_empty=True)
        for key in ("fps", "width", "height", "name", "background"):
            self.project.setdefault(key, normalized[key])
        for path in assets:
            self.add(self.relative(path.expanduser().resolve()))
        if index:
            self.load_scenes(index.resolve())
        manifest = self.storage/"imports.json"
        if manifest.is_file() and not manifest.is_symlink():
            pending = []
            for name in dict.fromkeys(json.loads(manifest.read_text(encoding="utf-8"))):
                if Path(name).name == name and not (self.storage/name).is_symlink() and (self.storage/name).is_file():
                    asset = self.add(self.relative(self.storage/name))
                    if asset["kind"] == "video":
                        pending.append(asset)
            for asset in pending:
                self.queue_scenes(asset)

    def relative(self, path):
        return os.path.relpath(path, self.root)

    def serve(self, path, suffix=None, options=None):
        key = "media/" + secrets.token_hex(12) + (suffix or path.suffix.lower())
        self.files[key] = Preview(path, self.cache/Path(key).name, options) if options else path
        return key

    def prepare_proxy(self, key):
        """One low-priority worker per editor. HTTP ranges reuse the same lock."""
        with self.lock:
            self.proxy_jobs.append(key)
            if len(self.proxy_jobs) > 1:
                return

        def build():
            while True:
                with self.lock:
                    current = self.proxy_jobs[0]
                    item = self.files[current]
                try:
                    item.get()
                except (OSError, ValueError):
                    # An original/browser fallback remains accessible if encoding fails.
                    pass
                with self.lock:
                    self.proxy_jobs.popleft()
                    if not self.proxy_jobs:
                        return
        threading.Thread(target=build, daemon=True).start()

    def add(self, name):
        if name in self.assets:
            return self.assets[name]
        file = (self.root/name).resolve(strict=True)
        if not file.is_file() or file.suffix.lower() not in EXTENSIONS:
            raise ValueError("Unsupported media file")
        meta = media_info(file)
        kind, codec = meta["kind"], meta["codec"]
        thumb = ""
        src = original = self.serve(file)
        optional = False
        if kind == "video":
            thumb = self.serve(file, ".jpg", ["-an", "-frames:v", "1", "-vf", "scale=240:-2"])
            native = (codec == "h264" and file.suffix.lower() == ".mp4" and not meta.get("alpha")
                      and meta.get("audioCodec") in {None, "aac", "mp3"})
            w, h = (1280, 720) if meta["width"] >= meta["height"] else (720, 1280)
            large = meta["width"] > w or meta["height"] > h
            optional = native and large and os.getenv("REEL_PREVIEW", "auto") != "original"
            if not native or optional:
                opts = ["-threads", "2", "-map", "0:V:0", "-map", "0:a:0?", "-vf",
                        f"scale='min({w},iw)':'min({h},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"]
                if meta.get("alpha"):
                    src = self.serve(file, ".webm", opts + ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
                                    "-deadline", "realtime", "-cpu-used", "5", "-c:a", "libopus"])
                else:
                    src = self.serve(file, ".mp4", opts + ["-c:v", "libx264", "-pix_fmt", "yuv420p",
                                    "-preset", "veryfast", "-c:a", "aac", "-movflags", "+faststart"])
        elif kind == "image":
            if file.suffix.lower() in {".heic", ".avif", ".tif", ".tiff"}:
                src = self.serve(file, ".png", ["-frames:v", "1"])
            thumb = src
        elif file.suffix.lower() not in {".m4a", ".mp3", ".wav", ".flac"}:
            src = self.serve(file, ".m4a", ["-vn", "-c:a", "aac"])
        asset = dict(meta, path=name, name=file.name, src=src, thumb=thumb)
        if optional:
            asset["original"] = original
            self.files[src].fallback = file
            self.prepare_proxy(src)
        self.assets[name] = asset
        return asset

    def queue_scenes(self, asset):
        """One worker per editor. Only imported videos enter the private cache."""
        src = self.root/asset["path"]
        stat = src.stat()
        vlm = os.getenv("REEL_STUDIO_LOCAL_VLM", "").strip()
        stamp = f"v5-words/{int(speech_ready())}/{vlm}/{src.name}/{stat.st_size}/{stat.st_mtime_ns}"
        key = hashlib.sha256(stamp.encode()).hexdigest()[:32]
        with self.lock:
            self.scene_jobs.append((src, key))
            if len(self.scene_jobs) == 1:
                threading.Thread(target=self.process_scenes, daemon=True).start()

    def process_scenes(self):
        while True:
            with self.lock:
                src, key = self.scene_jobs[0]
            try:
                folder = directory(self.storage/"scenes")/key
                if folder.is_symlink() or src.is_symlink() or src.resolve().parent != self.storage:
                    raise ValueError("Invalid import cache path")
                if not folder.exists():
                    self.index_video(src, folder)
                index = folder/"index.json"
                if index.is_symlink() or not index.is_file() or index.stat().st_size > MAX_JSON:
                    raise ValueError("Invalid scene cache")
                with self.lock:
                    self.load_scenes(index, imported=self.relative(src))
            except Exception:
                # Import succeeded independently. Preserve editing and drain the queue.
                with self.lock:
                    self.index_errors.append(src.name)
            finally:
                with self.lock:
                    self.scene_jobs.popleft()
                    if not self.scene_jobs:
                        return

    @staticmethod
    def index_video(src, folder):
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("scenes.py")),
               "index", str(src), "--out", str(folder), "--auto-speech"]
        vlm = os.getenv("REEL_STUDIO_LOCAL_VLM", "").strip()
        if vlm:
            cmd.extend(["--ollama", vlm])
        if sys.platform == "darwin":
            result = subprocess.run(cmd, capture_output=True, timeout=1800)
            if not result.returncode:
                return
            if b"Vision" not in result.stderr:
                raise ValueError("Scene analysis failed")
        subprocess.run(cmd + ["--no-vision"], capture_output=True, timeout=1800, check=True)

    def scene_status(self, after=0):
        with self.lock:
            return dict(scenes=self.scenes[after:], indexing=len(self.scene_jobs),
                        indexErrors=list(self.index_errors),
                        semantic=bool(self.semantic_index or self.import_indices))

    def load_scenes(self, index, imported=None):
        if index.is_dir():
            index = index/"index.json"
        aliases, rows = {}, []
        used = {s["id"] for s in self.scenes}
        known = {(self.root/name).resolve(): name for name in self.assets}
        for scene in json.loads(index.read_text(encoding="utf-8"))["scenes"]:
            if imported:
                # An imported cache cannot register paths from its JSON as new media.
                name = imported
                original = scene["id"]
                if original in aliases or not isinstance(original, str):
                    raise ValueError("Invalid cached scene ID")
                sid = index.parent.name + "-" + original
                while sid in used:
                    sid = "_" + sid
                aliases[original] = sid
            else:
                path = (index.parent/scene["path"]).resolve()
                name = known.setdefault(path, self.relative(path))
                sid = scene.get("id", f"scene-{len(rows)}")
            used.add(sid)
            asset = self.add(name)
            image = (index.parent/scene["thumbnail"]).resolve()
            thumb = asset["thumb"]
            if index.parent in image.parents and image.is_file() and image.suffix.lower() in IMAGES:
                thumb = self.serve(image)
            labels = scene.get("labels", [])
            tokens = set(labels) | set(words(" ".join(labels)))
            synonyms = {item for term in tokens for item in related(term)}
            rows.append(dict(scene, id=sid, path=name, thumbnail=thumb, searchTerms=" ".join(sorted(synonyms))))
        self.scenes.extend(rows)
        if index.name == "index.json" and (semantic.MODEL/"text_model_quantized.onnx").is_file():
            if imported:
                self.import_indices[index.parent] = aliases
            else:
                self.semantic_index = index.parent

    def rank_scenes(self, query):
        if not isinstance(query, str) or not query.strip() or len(query) > 400:
            raise ValueError("Enter a short description")
        cmd = [sys.executable, "-B", str(Path(semantic.__file__).resolve())]
        with self.semantic_lock, tempfile.TemporaryDirectory(dir=self.cache) as temp:
            with self.lock:
                sources = list(self.import_indices.items())
                if self.semantic_index:
                    sources.insert(0, (self.semantic_index, None))
            if not sources:
                raise ValueError("Load a scene index and install the local CLIP model")
            rows, vectors = [], {}
            for i, (folder, aliases) in enumerate(sources):
                if aliases is not None and (folder.is_symlink() or (folder/"clip.json").is_symlink()
                                            or (folder/"index.json").is_symlink()):
                    raise ValueError("Invalid cached index path")
                if not (folder/"clip.json").is_file():
                    dest = Path(temp)/str(i) if aliases is not None else self.cache/"semantic-index"
                    subprocess.run(cmd+["index", str(folder), "--out", str(dest)],
                                   capture_output=True, check=True, timeout=600)
                    if aliases is not None:
                        replace(folder/"clip.json", (dest/"clip.json").read_bytes())
                    else:
                        self.semantic_index = folder = dest
                if len(sources) == 1 and aliases is None:
                    break
                saved = json.loads((folder/"clip.json").read_text(encoding="utf-8"))
                if saved["revision"] != semantic.REVISION:
                    raise ValueError("Rebuild the outdated CLIP index")
                for row in semantic.read(folder)["scenes"]:
                    sid = aliases[row["id"]] if aliases is not None else row["id"]
                    rows.append(dict(row, id=sid))
                    vectors[sid] = saved["vectors"][row["id"]]
            if rows:
                # Embed the query only once, then rank every library on the same scale.
                folder = Path(temp)
                (folder/"index.json").write_bytes(encoded(dict(version=1, scenes=rows)))
                (folder/"clip.json").write_bytes(encoded(dict(revision=semantic.REVISION, vectors=vectors)))
            result = subprocess.run(cmd+["search","--limit","50","--json","--",str(folder),query],
                                    capture_output=True, check=True, timeout=90)
            return [hit["id"] for hit in json.loads(result.stdout)]

    @staticmethod
    def media_paths(project):
        for clip in project["clips"]:
            if clip.get("kind") == "text":
                if clip.get("path"):
                    raise ValueError("A title cannot reference a file")
            else:
                yield clip["path"]

    def check(self, project, allow_empty=False):
        for path in self.media_paths(project):
            if path not in self.assets:
                raise ValueError("Import the file before adding it to the timeline")
        return validate(project, self.root, allow_empty=allow_empty)

    def restore_version(self, version_id):
        """Only an explicit, saved version of this project can reintroduce old media."""
        previous = versions.load_version(self.path, version_id)
        if len(encoded(previous)) > MAX_JSON:
            raise ValueError("Saved version is too large")
        # Validate the entire snapshot before exposing any new media URLs. Save and render
        # still require pre-registered assets for all paths supplied by the browser.
        paths = list(self.media_paths(previous))
        normalized = validate(previous, self.root, allow_empty=True)
        for prop in ("fps", "width", "height", "name", "background"):
            previous.setdefault(prop, normalized[prop])
        for path in paths:
            self.add(path)
        return previous

    def save(self, project):
        with self.lock:
            self.check(project, allow_empty=True)
            data = encoded(project)
            if self.path.is_symlink() or self.path.read_bytes() != self.raw:
                raise ValueError("Project changed outside this session. Reopen it before saving.")
            if data != self.raw:
                versions.snapshot(self.path, "Перед сохранением", raw=self.raw)
                replace(self.storage/"previous.json", self.raw)
                replace(self.path, data)
                self.project, self.raw = project, data

    def render(self, project, options=None):
        with self.lock:
            if self.state["state"] == "running":
                raise ValueError("An export is already running")
            self.check(project)
            folder = directory(self.root/"exports") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            self.state = {"state": "running", "progress": 0}

        def progress(fraction):
            self.state = {"state": "running", "progress": max(0, min(fraction, .999))}

        def work():
            try:
                result = timeline.render(project, self.root, folder, progress=progress, **(options or {}))
                with self.lock:
                    if not options:
                        self.last_full_export = (project, result)
                    else:
                        self.last_full_export = None
                    self.state = {"state": "done", "progress": 1, "url": self.serve(result),
                                  "filename": "Reel" + result.suffix}
            except Exception as exc:
                self.state = {"state": "error", "progress": 0, "error": str(exc)[:700]}

        threading.Thread(target=work, daemon=False).start()

    def upload(self, name, stream, length):
        if (not name or name.startswith(".") or re.search(r"[/\\\x00-\x1f]", name)
                or len(name.encode()) > 205 or Path(name).suffix.lower() not in EXTENSIONS):
            raise ValueError("Unsupported import filename")
        dest = self.storage/name
        with tempfile.TemporaryDirectory(dir=self.storage) as temp:
            path = Path(temp)/name
            with path.open("xb") as file:
                copy_bytes(stream, file, length)
            media_info(path)
            with self.lock:
                if dest.exists() or dest.is_symlink():
                    dest = self.storage/(secrets.token_hex(4)+"-"+name)
                os.link(path, dest)
                asset = self.add(self.relative(dest))
                names = [(self.root/p).name for p in self.assets if (self.root/p).resolve().parent == self.storage]
                replace(self.storage/"imports.json", encoded(names))
                if asset["kind"] == "video":
                    self.queue_scenes(asset)
                return asset


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # The URL carries a session capability. Never print it in access logs.
        pass

    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def reply(self, body, code=200):
        data = encoded(body)
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_file(self, file):
        if isinstance(file, Preview):
            try:
                file = file.get()
            except (OSError, ValueError):
                if not hasattr(file, "fallback"):
                    raise
                file = file.fallback
        with file.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            header = self.headers.get("Range")
            try:
                start, stop = bounds(header, size)
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206 if header else 200)
            self.send_header("Content-Type", mimetypes.guess_type(str(file))[0] or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(stop-start))
            if header:
                self.send_header("Content-Range", f"bytes {start}-{stop-1}/{size}")
            self.end_headers()
            if self.command != "HEAD":
                stream.seek(start)
                copy_bytes(stream, self.wfile, stop-start)

    def process(self):
        server = self.server
        origin = self.headers.get("Origin")
        if (self.headers.get("Host") != server.host or not self.path.startswith(server.prefix)
                or (origin is not None and origin != server.origin)
                or (self.command == "POST" and origin != server.origin)):
            return self.reply({"error": "Invalid session or origin"}, 403)
        url = urlsplit(self.path[len(server.prefix):])
        key, session = url.path, server.session
        if self.command == "POST":
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or self.headers.get("Transfer-Encoding"):
                return self.reply({"error": "Include a Content-Length"}, 411)
            if key == "api/import":
                name = parse_qs(url.query).get("name", [""])[0]
                return self.reply({"asset": session.upload(name, self.rfile, length)})
            if length > MAX_JSON:
                return self.reply({"error": "Project is too large"}, 413)
            if key == "api/validate":
                data = json.loads(self.rfile.read(length))
                with session.lock:
                    session.check(data, allow_empty=True)
                return self.reply({"ok": True})
            if key.startswith("api/tool/"):
                name = TOOLS.get(key[len("api/tool/"):])
                if name is None:
                    return self.reply({"error": "No such editor tool"}, 404)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("Invalid tool request")
                with session.lock:
                    session.check(data["project"], allow_empty=True)
                    tool = importlib.import_module(name)
                    if name not in ("tool_chat", "tool_voice_chat"):
                        result = tool.handle(session, data)
                # Network-free inference can still take a minute. Read-only
                # planners acquire the lock just for their catalog snapshot.
                if name in ("tool_chat", "tool_voice_chat"):
                    result = tool.handle(session, data)
                return self.reply(result)
            if key == "api/render-options" and hasattr(timeline, "export_options"):
                data = json.loads(self.rfile.read(length))
                session.render(data["project"], timeline.export_options(data["options"]))
                return self.reply({"ok": True})
            if key == "api/quotes":
                data = json.loads(self.rfile.read(length))
                phrase = data.get("phrase") if isinstance(data, dict) else None
                if not isinstance(phrase, str) or not 1 <= len(phrase.strip()) <= 400:
                    raise ValueError("Expected a short phrase")
                with session.lock:
                    items = list(session.scenes)
                return self.reply(quotes(items, phrase)[:100])
            if key == "api/rank":
                query = json.loads(self.rfile.read(length))["query"]
                return self.reply(session.rank_scenes(query))
            if key == "api/sfx":
                effect = json.loads(self.rfile.read(length))["id"]
                if not isinstance(effect, str) or effect not in sfx.LIBRARY:
                    raise ValueError("Unknown sound")
                with tempfile.TemporaryDirectory(dir=session.cache) as temp:
                    wav = sfx.create(effect, Path(temp)/f"{effect}.wav")
                    with wav.open("rb") as stream:
                        return self.reply({"asset": session.upload(wav.name, stream, wav.stat().st_size)})
            if key in ("api/snapshot", "api/restore"):
                data = json.loads(self.rfile.read(length))
                with session.lock:
                    if key == "api/snapshot":
                        info = versions.snapshot(session.path, data["name"], raw=session.raw)
                        return self.reply(info)
                    # Load into the browser as an undoable edit. Only Save writes it to disk.
                    if not isinstance(data, dict) or set(data) != {"id"}:
                        raise ValueError("Expected a version ID only")
                    return self.reply(session.restore_version(data["id"]))
            if key in ("api/save", "api/render"):
                project = json.loads(self.rfile.read(length))
                action = session.save if key == "api/save" else session.render
                action(project)
                return self.reply({"ok": True})
        elif key in PAGES:
            return self.send_file(STATIC / PAGES[key])
        elif key == "api/export-presets" and hasattr(timeline, "EXPORT_PRESETS"):
            return self.reply(timeline.EXPORT_PRESETS)
        elif key == "api/tasks":
            return self.reply(tool_tasks.status(session))
        elif key == "api/tools":
            return self.reply({"scripts": FRONTENDS})
        elif key == "api/project":
            with session.lock:
                snapshot = dict(project=session.project, assets=list(session.assets.values()), **session.scene_status())
            return self.reply(snapshot)
        elif key == "api/scenes":
            after = int(parse_qs(url.query).get("after", ["0"])[0])
            return self.reply(session.scene_status(max(0, after)))
        elif key == "api/sfx":
            return self.reply(sfx.catalog())
        elif key == "api/versions":
            return self.reply(versions.list_versions(session.path))
        elif key == "api/status":
            return self.reply(session.state)
        elif key in session.files:
            return self.send_file(session.files[key])
        self.reply({"error": "No such resource"}, 404)

    def dispatch(self):
        try:
            self.process()
        except (ConnectionError, TimeoutError):
            pass  # The player cancelled a range request during a seek.
        except (ValueError, IndexError, KeyError, TypeError, AttributeError, ImportError, OSError, RuntimeError,
                OverflowError, RecursionError, subprocess.SubprocessError) as error:
            self.reply({"error": str(error)[:700]}, 400)

    do_GET = do_HEAD = do_POST = dispatch


class Server(ThreadingHTTPServer):
    def __init__(self, session, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.session = session
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host
        self.prefix = "/" + secrets.token_urlsafe(24) + "/"
        self.url = self.origin + self.prefix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--asset", action="append", type=Path, default=[], help="Additional local media")
    parser.add_argument("--index", type=Path, help="Local scene index.json or its directory")
    parser.add_argument("--port", type=int, default=0, help="Default selects an available port")
    parser.add_argument("--open", action="store_true", help="Open the default browser")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 to 65535")
    try:
        with tempfile.TemporaryDirectory(prefix="reel-preview-") as temp:
            project = Project(args.project, Path(temp), args.asset, args.index)
            with Server(project, args.port) as httpd, tool_tasks.scheduler(project):
                print(httpd.url, flush=True)
                if args.open:
                    webbrowser.open(httpd.url)
                httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
