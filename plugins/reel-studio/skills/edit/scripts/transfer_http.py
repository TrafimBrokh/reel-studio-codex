"""Small HTTPS primitives for explicit, user-authorized media transfers."""
import http.client
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from project import MEDIA, media_info

MIB = 1024 * 1024
ORIGINS = {
    "www.googleapis.com": "REEL_GOOGLE_DRIVE_TOKEN",
    "api.dropboxapi.com": "REEL_DROPBOX_TOKEN",
    "content.dropboxapi.com": "REEL_DROPBOX_TOKEN",
}


@contextmanager
def request(host, method, path, body=None, headers=None):
    """Send only to a known origin. http.client never follows redirects."""
    if host not in ORIGINS or not path.startswith("/") or path.startswith("//"):
        raise ValueError("Invalid cloud API endpoint")
    key = ORIGINS[host]
    token = os.environ.get(key, "").strip()
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError(f"Set a valid OAuth access token in {key}")
    conn = http.client.HTTPSConnection(host, timeout=120)
    try:
        conn.request(method, path, body=body,
                     headers=dict(headers or {}, Authorization="Bearer " + token))
        response = conn.getresponse()
        if response.status not in (200, 201):
            # Never include response bodies, redirect URLs or upload session IDs.
            raise ValueError(f"{host} HTTP {response.status}. Check permissions and the destination.")
        yield response
    except (http.client.HTTPException, OSError, UnicodeError):
        raise ValueError("Transfer interrupted. Check the destination before retrying.") from None
    finally:
        conn.close()


def metadata(response):
    try:
        value = json.loads(response.read(4 * MIB + 1))
        if isinstance(value, dict):
            return value
    except (ValueError, RecursionError):
        pass
    raise ValueError("Invalid cloud metadata")


def export_size(path):
    if (path.is_symlink() or not path.is_file() or
            path.suffix.lower() not in (".mp4", ".mov", ".webm", ".m4v")):
        raise ValueError("Choose one regular video export")
    if media_info(path)["kind"] != "video":
        raise ValueError("Choose a video export")
    return path.stat().st_size


@contextmanager
def fresh_media(out, limit_mib):
    if out.suffix.lower().lstrip(".") not in MEDIA or limit_mib < 1:
        raise ValueError("Use a supported media extension and a positive --max-mib")
    if out.exists() or out.is_symlink():
        raise ValueError("Choose an unused output path")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        partial = Path(tmp) / ("import" + out.suffix)

        def copy(response):
            size = response.getheader("Content-Length")
            expected = int(size) if size is not None else None
            limit = limit_mib * MIB
            if expected is not None and not 0 < expected <= limit:
                raise ValueError("Empty file or download exceeds --max-mib")
            with partial.open("xb") as f:
                while True:
                    data = response.read(MIB)
                    if not data:
                        break
                    if f.tell() + len(data) > limit:
                        raise ValueError("Download exceeds --max-mib")
                    f.write(data)
                if expected is not None and f.tell() != expected:
                    raise ValueError("Incomplete download")

        yield copy
        media_info(partial)
        os.link(partial, out)  # Atomic, fails if another writer got there first.


def run_cli(parser, action, argv):
    args = parser.parse_args(argv)
    try:
        result = action(args)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=True))
