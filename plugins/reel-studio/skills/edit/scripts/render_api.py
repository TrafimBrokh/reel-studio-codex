"""Serve registered timelines over an authenticated loopback HTTP API."""
import argparse
import copy
import json
import os
import re
import secrets
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import timeline
from project import validate


def register(bindings):
    """Freeze allowed projects at startup. Media must remain available on disk."""
    projects = {}
    for value in bindings:
        alias, _, filename = value.partition("=")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", alias) or alias in projects:
            raise ValueError("Provide unique project aliases using letters, numbers, - or _")
        path = Path(filename).expanduser().resolve(strict=True)
        if path.suffix.lower() != ".json" or not path.is_file():
            raise ValueError("Register each project with --project NAME=FILE.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        validate(data, path.parent)
        projects[alias] = data, path.parent
    if not projects:
        raise ValueError("Register at least one project")
    return projects


class RenderServer(ThreadingHTTPServer):
    def __init__(self, bindings, output, token, port=0, notify=None):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", token):
            raise ValueError("Set REEL_API_TOKEN to a random URL-safe token of 32 to 128 characters")
        self.authorization = ("Bearer " + token).encode()
        self.projects = register(bindings)
        self.root = Path(output).expanduser().absolute()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.jobs = {}
        self.lock = threading.Lock()
        self.notify = notify
        self.renders = ThreadPoolExecutor(max_workers=1)
        self.deliveries = ThreadPoolExecutor(max_workers=1)
        super().__init__(("127.0.0.1", port), Handler)

    def server_close(self):
        super().server_close()
        self.renders.shutdown(wait=True)
        self.deliveries.shutdown(wait=True)

    def submit(self, params):
        if not isinstance(params, dict) or set(params) - {"project", "format", "size", "duck"}:
            raise ValueError()
        alias, fmt = params.get("project"), params.get("format", "mp4")
        duck, size = params.get("duck", False), params.get("size")
        if not isinstance(alias, str) or alias not in self.projects or fmt not in ("mp4", "webm"):
            raise ValueError()
        if type(duck) is not bool:
            raise ValueError()
        if size is not None:
            if not isinstance(size, str) or not re.fullmatch("[0-9]{2,4}x[0-9]{2,4}", size):
                raise ValueError()
            if any(n % 2 or not 64 <= n <= 4096 for n in map(int, size.split("x"))):
                raise ValueError()
        with self.lock:
            busy = sum(j["state"] in ("running", "queued") for j in self.jobs.values())
            if busy >= 8 or len(self.jobs) >= 128:
                return None
            key = secrets.token_hex(16)
            job = dict(id=key, state="queued", format=fmt, progress=0)
            self.jobs[key] = job
            self.renders.submit(self.render, key, alias, fmt, size, duck)
            return job.copy()

    def update(self, key, **values):
        with self.lock:
            self.jobs[key].update(values)

    def render(self, key, alias, fmt, size, duck):
        data, folder = self.projects[alias]
        self.update(key, state="running")
        try:
            timeline.render(copy.deepcopy(data), folder, self.root/key, size=size, fmt=fmt,
                            duck=duck, progress=lambda v: self.update(key, progress=round(v, 3)))
            file = self.root/key/("export." + fmt)
            if not file.is_file() or file.is_symlink() or not file.stat().st_size:
                raise ValueError("Missing export")
            state = "done"
        except Exception as error:
            try:
                (self.root/(key+".log")).write_text(str(error), encoding="utf-8")
            except OSError:
                pass
            state = "error"
        changes = dict(state=state)
        if state == "done":
            changes.update(progress=1, result=f"/v1/jobs/{key}/result")
        if self.notify:
            changes.update(notification="pending")
        self.update(key, **changes)
        if self.notify:
            self.deliveries.submit(self.deliver, key, state, fmt)

    def deliver(self, key, state, fmt):
        try:
            self.notify(dict(id=key, state=state, format=fmt))
        except Exception:
            self.update(key, notification="failed")
        else:
            self.update(key, notification="sent")


class Handler(BaseHTTPRequestHandler):
    server_version = "ReelStudio"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass

    def headers_for(self, code, kind, length):
        self.send_response(code)
        if code == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def reply(self, code, value):
        body = json.dumps(value, separators=(",", ":")).encode()
        self.headers_for(code, "application/json", len(body))
        self.wfile.write(body)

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

        if self.command == "POST" and self.path == "/v1/jobs":
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "Expected JSON"})
            lengths = self.headers.get_all("Content-Length", [])
            if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                    or not re.fullmatch("[0-9]{1,4}", lengths[0]) or not 1 <= int(lengths[0]) <= 4096):
                return self.reply(400, {"error": "Use an explicit length from 1 to 4096"})
            try:
                raw = self.rfile.read(int(lengths[0]))
                if len(raw) != int(lengths[0]):
                    raise ValueError()
                job = server.submit(json.loads(raw.decode("utf-8")))
            except (ValueError, RecursionError):
                return self.reply(400, {"error": "Invalid project alias or options"})
            if job is None:
                return self.reply(429, {"error": "Session capacity reached"})
            return self.reply(202, job)
        if self.command == "GET":
            if self.path == "/v1/projects":
                return self.reply(200, {"projects": sorted(server.projects)})
            match = re.fullmatch(r"/v1/jobs/([a-f0-9]{32})(/result)?", self.path)
            if match:
                key, result = match.groups()
                with server.lock:
                    job = server.jobs.get(key, {}).copy()
                if job and not result:
                    return self.reply(200, job)
                if job and job["state"] != "done":
                    return self.reply(409, {"error": "No completed export"})
                if job:
                    fmt = job["format"]
                    file = server.root/key/("export."+fmt)
                    if file.is_file() and not file.is_symlink() and not file.parent.is_symlink():
                        with file.open("rb") as stream:
                            self.headers_for(200, "video/"+fmt, os.fstat(stream.fileno()).st_size)
                            return shutil.copyfileobj(stream, self.wfile)
        self.reply(404, {"error": "Unknown resource"})

    def dispatch(self):
        try:
            self.route()
        except (ConnectionError, TimeoutError):
            pass

    do_GET = do_POST = dispatch


def main(notify=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", action="append", required=True, metavar="NAME=FILE.json")
    parser.add_argument("--out", type=Path, required=True, help="Fresh private output folder")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 to 65535")
    token = os.environ.pop("REEL_API_TOKEN", "")
    try:
        with RenderServer(args.project, args.out, token, args.port, notify) as server:
            print(f"http://127.0.0.1:{server.server_port}/v1", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
