"""Same-origin, single-owner rendering and speech worker for the mobile web app."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import mmap
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit

from captions import read_srt
from project import MEDIA
import timeline

JOBS = "/api/mobile/jobs"
MAX_UPLOAD = 1024**3
STATIC = {".mjs", ".js", ".html", ".css", ".svg", ".png", ".webmanifest"}


def stream_n(src, dest, length):
    while length:
        data = src.read(min(1024**2, length))
        if not data:
            raise ValueError("Incomplete upload")
        dest.write(data)
        length -= len(data)


def unpack(stream, content_type, length, folder):
    """Spool multipart bytes to disk. Only use generated paths for stored files."""
    msg = Message()
    msg["Content-Type"] = content_type
    boundary = msg.get_boundary()
    if msg.get_content_type() != "multipart/form-data" or not boundary or not re.fullmatch(
            r"[0-9A-Za-z'()+_,./:=?-]{1,70}", boundary):
        raise ValueError("Expected multipart form")
    marker = b"--" + boundary.encode("ascii")
    fields, files = {}, {}
    with tempfile.TemporaryFile(dir=folder) as temp:
        stream_n(stream, temp, length)
        temp.flush()
        with mmap.mmap(temp.fileno(), 0, access=mmap.ACCESS_READ) as body:
            if body.read(len(marker)) != marker:
                raise ValueError("Invalid first boundary")
            for _ in range(204):
                token = body.read(2)
                if token == b"--":
                    if length-body.tell() > 2 or body.read() not in (b"", b"\r\n"):
                        raise ValueError("Invalid final boundary")
                    return fields, files
                if token != b"\r\n":
                    raise ValueError("Expected boundary")
                end = body.find(b"\r\n\r\n", body.tell(), body.tell()+8192)
                if end == -1:
                    raise ValueError("Missing header")
                headers = BytesParser().parsebytes(body[body.tell():end]+b"\r\n\r\n")
                field = headers.get_param("name", header="content-disposition")
                start = end + 4
                stop = body.find(b"\r\n"+marker, start)
                if stop == -1 or start >= stop:
                    raise ValueError("Invalid part")
                if field == "files":
                    # Browser FormData includes a raw UTF-8 quoted filename.
                    disposition = body[body.tell():end]
                    match = re.search(rb'(?:^|;)\s*filename="([^"\r\n]+)"', disposition)
                    name = match[1].decode("utf-8") if match else ""
                    ext = Path(name).suffix.lower()
                    if (not name or name in files or len(files) >= 200 or "/" in name
                            or "\\" in name or "\x00" in name or MEDIA.get(ext.lstrip(".")) not in ("video", "audio")):
                        raise ValueError("Invalid file")
                    dst = folder/f"asset-{len(files):03d}{ext}"
                    body.seek(start)
                    with dst.open("xb") as out:
                        stream_n(body, out, stop-start)
                    files[name] = dst
                elif field in {"project", "operation", "source"} and field not in fields and stop-start < 4*1024**2:
                    fields[field] = body[start:stop].decode("utf-8")
                else:
                    raise ValueError("Unexpected field")
                body.seek(stop+2+len(marker))
    raise ValueError("Too many parts")


def inputs(fields, files):
    project = json.loads(fields["project"])
    op = fields["operation"]
    if not isinstance(project, dict) or not isinstance(project.get("clips"), list):
        raise ValueError("No timeline")
    if op == "captions":
        source = next((c for c in project["clips"] if c.get("id") == fields["source"]), {})
        if len(files) != 1 or source.get("path") not in files:
            raise ValueError("Select exactly one recording")
        return op, files[source["path"]]
    if op != "render" or not files or len(project["clips"]) > 6000:
        raise ValueError("Invalid render")
    used = set()
    for c in project["clips"]:
        if c.get("kind") in ("video", "audio") and c.get("path") in files:
            used.add(c["path"])
            c["path"] = files[c["path"]].name
        elif c.get("kind") != "text" or "path" in c:
            raise ValueError("Only uploaded files are allowed")
    if used != files.keys():
        raise ValueError("Unused media")
    return op, project


def run_job(folder, op, data, progress):
    if op == "render":
        timeline.render(data, folder, folder/"final", progress=progress)
    else:
        srt = folder/"speech.srt"
        progress(.05)
        subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("transcribe.py")),
                        str(data), "--srt", str(srt)], check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=3600)
        segments = [dict(start=a/1000, end=b/1000, text=text) for a, b, text in read_srt(srt, 1000)]
        (folder/"captions.json").write_text(json.dumps({"segments": segments}), encoding="utf-8")


class MobileServer(ThreadingHTTPServer):
    def __init__(self, web, root, token, port=0, origin=None):
        self.web, self.root = Path(web).resolve(), Path(root).resolve()
        if not (self.web/"mobile.mjs").is_file() or self.web in (self.root, *self.root.parents):
            raise ValueError("Keep the private job folder outside the mobile app")
        if not re.fullmatch(r"[!-~]{24,256}", token):
            raise ValueError("Use a private REEL_MOBILE_TOKEN of 24–256 ASCII characters")
        if origin and not re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?", origin):
            raise ValueError("Use the HTTPS origin without a trailing slash")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.token = "Bearer " + token
        self.slots = threading.BoundedSemaphore(4)
        self.workers = ThreadPoolExecutor(max_workers=1)
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = origin or f"http://127.0.0.1:{self.server_port}"
        self.host = urlsplit(self.origin).netloc

    def server_close(self):
        super().server_close()
        self.workers.shutdown(wait=True)

    def execute(self, folder, op, data):
        previous = -1

        def progress(value):
            nonlocal previous
            percent = min(99, int(value*100))
            if previous != percent:
                update(folder, "running", percent)
                previous = percent

        try:
            progress(0)
            run_job(folder, op, data, progress)
            update(folder, "done", 100)
        except Exception:
            update(folder, "failed", 0)
        finally:
            self.slots.release()


def update(folder, state, progress):
    result = {"id": folder.name, "state": state, "progress": progress}
    temp = folder/"status.tmp"
    temp.write_text(json.dumps(result), encoding="utf-8")
    temp.replace(folder/"status.json")
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def deliver(self, code, payload):
        if isinstance(payload, Path):
            content = {".mjs": "text/javascript", ".webmanifest": "application/manifest+json"}.get(
                payload.suffix, mimetypes.guess_type(str(payload))[0])
            length = payload.stat().st_size
        else:
            payload = json.dumps(payload).encode()
            length, content = len(payload), "application/json"
        self.send_response(code)
        self.send_header("Content-Type", content or "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if isinstance(payload, Path):
            with payload.open("rb") as stream:
                shutil.copyfileobj(stream, self.wfile, length=1024**2)
        else:
            self.wfile.write(payload)

    def auth(self):
        if self.headers.get("Host") != self.server.host or self.headers.get("Origin", self.server.origin) != self.server.origin:
            return False
        return secrets.compare_digest(self.headers.get("Authorization", "").encode(), self.server.token.encode())

    def do_GET(self):
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            name = "index.html" if path == "/" else path[1:]
            asset = self.server.web/name
            if (self.headers.get("Host") == self.server.host and asset.parent == self.server.web
                    and asset.suffix in STATIC and not asset.is_symlink() and asset.is_file()):
                return self.deliver(200, asset)
            return self.deliver(404, {})
        if not self.auth():
            return self.deliver(401, {})
        match = re.fullmatch(JOBS + r"/([a-f0-9]{32})(/result)?", path)
        if not match:
            return self.deliver(404, {})
        folder = self.server.root/match[1]
        status = folder/"status.json"
        if not status.is_file() or folder.is_symlink():
            return self.deliver(404, {})
        if not match[2]:
            return self.deliver(200, status)
        if json.loads(status.read_text())["state"] != "done":
            return self.deliver(409, {})
        video = folder/"final/export.mp4"
        return self.deliver(200, video if video.exists() else folder/"captions.json")

    def do_POST(self):
        if not self.auth():
            return self.deliver(401, {})
        if self.path != JOBS:
            return self.deliver(404, {})
        size = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not re.fullmatch("[0-9]{1,12}", size):
            return self.deliver(411, {})
        if not 0 < int(size) <= MAX_UPLOAD:
            return self.deliver(413, {})
        if not self.server.slots.acquire(False):
            return self.deliver(429, {})
        folder = self.server.root/secrets.token_hex(16)
        created = False
        submitted = False
        try:
            folder.mkdir(mode=0o700)
            created = True
            self.connection.settimeout(180)
            data = unpack(self.rfile, self.headers.get("Content-Type", ""), int(size), folder)
            op, value = inputs(*data)
            reply = update(folder, "queued", 0)
            self.server.workers.submit(self.server.execute, folder, op, value)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError):
            code, reply = 400, {"error": "Check the project, filenames and media."}
        else:
            submitted = True
            code = 202
        finally:
            if not submitted:
                # Finish cleanup before the client can see the rejection and retry.
                if created:
                    shutil.rmtree(folder, ignore_errors=True)
                self.server.slots.release()
        self.deliver(code, reply)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", type=Path, default=Path("mobile"))
    parser.add_argument("--jobs", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--origin", help="Exact HTTPS origin of a trusted private reverse proxy")
    args = parser.parse_args()
    with MobileServer(args.web, args.jobs, os.getenv("REEL_MOBILE_TOKEN", ""), args.port, args.origin) as server:
        print(server.origin, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
