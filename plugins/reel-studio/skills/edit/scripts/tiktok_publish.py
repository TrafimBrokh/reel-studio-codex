"""Review and approve a TikTok direct post on this computer."""
import argparse
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
from string import Template
from threading import Lock
from urllib.parse import parse_qs

import tiktok
from media_ranges import bounds, copy_bytes

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "tiktok"
AUDIENCES = {"SELF_ONLY": "Only me", "PUBLIC_TO_EVERYONE": "Everyone",
             "MUTUAL_FOLLOW_FRIENDS": "Friends", "FOLLOWER_OF_CREATOR": "Followers"}
INTERACTIONS = ("comment", "duet", "stitch")


def identity(video):
    s = video.stat()
    return s.st_dev, s.st_ino, s.st_mtime_ns, s.st_size


def creator(username, duration):
    info = tiktok.api("creator_info/query/", {})
    if not username or info.get("creator_username") != username:
        raise ValueError("The token does not match the confirmed creator")
    if duration > info.get("max_video_post_duration_sec", 0):
        raise ValueError("Export exceeds the current creator duration limit")
    if not info.get("creator_nickname") or not info.get("privacy_level_options"):
        raise ValueError("No current TikTok publishing options available")
    return info


def review(info, video, title):
    options = "".join(f'<option value="{key}">{AUDIENCES[key]}</option>'
                      for key in info["privacy_level_options"] if key in AUDIENCES)
    checks = ""
    for key in INTERACTIONS:
        disabled = "disabled" if info.get(key + "_disabled", True) else ""
        checks += f'<label><input type="checkbox" name="{key}" {disabled}> {key.title()}</label>'
    return Template((ASSETS / "review.html").read_text(encoding="utf-8")).substitute(
        nickname=html.escape(info["creator_nickname"]), username=html.escape(info["creator_username"]),
        filename=html.escape(video["file"]), duration=round(video["duration"], 2),
        title=html.escape(title), options=options, interactions=checks).encode()


def settings(fields, info):
    if fields.get("consent") != "on":
        raise ValueError("Explicit creator consent is required")
    privacy = fields.get("privacy")
    if privacy not in AUDIENCES or privacy not in info["privacy_level_options"]:
        raise ValueError("Choose a currently available privacy setting")
    title = fields.get("title", "")
    if len(title.encode("utf-16-le")) > 4400:
        raise ValueError("Caption exceeds the TikTok limit")
    paid = fields.get("partner") == "on"
    own = fields.get("own") == "on"
    if (fields.get("commercial") == "on") != (paid or own):
        raise ValueError("Review commercial content disclosure")
    if paid and privacy not in ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS"):
        raise ValueError("Choose friends or public visibility for branded content")
    post = dict(title=title, privacy_level=privacy, brand_organic_toggle=own,
                brand_content_toggle=paid, is_aigc=fields.get("aigc") == "on")
    for key in INTERACTIONS:
        enabled = fields.get(key) == "on"
        if enabled and info.get(key + "_disabled", True):
            raise ValueError(f"{key} is unavailable for this creator")
        post["disable_" + key] = not enabled
    return post


class Review(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, code, body, mime="text/plain; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'unsafe-inline'; media-src 'self'; frame-ancestors 'none'; "
                         "form-action 'self'; base-uri 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(body if isinstance(body, int) else len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not isinstance(body, int):
            self.wfile.write(body)

    def verify(self):
        return self.headers.get("Host") == self.server.host and self.path.startswith(self.server.prefix)

    def do_GET(self):
        if not self.verify():
            return self.send(403, b"Invalid session")
        s = self.server
        route = self.path[len(s.prefix):]
        if route == "preview":
            try:
                if identity(s.path) != s.identity:
                    return self.send(409, b"File changed")
                size = s.identity[-1]
                header = self.headers.get("Range")
                start, stop = bounds(header, size)
                extra = {"Accept-Ranges": "bytes"}
                if header:
                    extra["Content-Range"] = f"bytes {start}-{stop-1}/{size}"
                with s.path.open("rb") as stream:
                    self.send(206 if header else 200, stop-start, tiktok.MIME[s.path.suffix.lower()], extra)
                    stream.seek(start)
                    copy_bytes(stream, self.wfile, stop-start)
            except ValueError:
                self.send(416, b"Range unavailable")
            except OSError:
                pass
        elif route == "review.js":
            self.send(200, (ASSETS / route).read_bytes(), "text/javascript")
        elif route == "":
            try:
                info = creator(s.username, s.video["duration"])
                self.send(200, review(info, s.video, s.title), "text/html; charset=utf-8")
            except ValueError as exc:
                self.send(400, str(exc).encode())
        else:
            self.send(404, b"Unknown resource")

    def do_POST(self):
        s = self.server
        if (not self.verify() or self.path != s.prefix + "publish"
                or self.headers.get("Origin") != "http://" + s.host
                or self.headers.get_content_type() != "application/x-www-form-urlencoded"
                or self.headers.get("Transfer-Encoding")):
            return self.send(403, b"Invalid request")
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 32000:
                raise ValueError("Invalid request size")
            values = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True, max_num_fields=16)
            if any(len(v) != 1 for v in values.values()):
                raise ValueError("Duplicate controls")
            fields = {k: v[0] for k, v in values.items()}
            with s.lock:
                if s.used:
                    return self.send(409, b"Already submitted. Check the original publish ID.")
                current = creator(s.username, s.video["duration"])
                post = settings(fields, current)
                if identity(s.path) != s.identity:
                    raise ValueError("Video changed. Start a new review.")
                s.used = True
            response = tiktok.upload(s.path, post)
            print(json.dumps(response), flush=True)
            self.send(200, json.dumps(response).encode(), "application/json")
        except ValueError as exc:
            self.send(400, str(exc).encode())
        except OSError:
            self.send(500, b"Check TikTok status before retrying.")


def start(path, username, title):
    expected = identity(path)
    video = tiktok.inspect(path)
    if username is None:
        print(json.dumps(dict(video, dry_run=True, destination="TikTok Direct Post", title=title)))
        return
    with ThreadingHTTPServer(("127.0.0.1", 0), Review) as server:
        server.path, server.video, server.identity = path, video, expected
        server.username, server.title = username, title
        server.lock, server.used = Lock(), False
        server.host = "127.0.0.1:" + str(server.server_port)
        server.prefix = "/" + secrets.token_urlsafe(24) + "/"
        print(f"Review in your local browser http://{server.host}{server.prefix}", flush=True)
        print("Stop with Ctrl+C after the result. Processing may take a few minutes.", flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("video", type=Path)
    parser.add_argument("--title", default="")
    parser.add_argument("--confirm-publish", metavar="USERNAME",
                        help="Enable live creator review. Posting still requires confirmation in the browser.")
    args = parser.parse_args()
    try:
        start(args.video.resolve(strict=True), args.confirm_publish, args.title)
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
