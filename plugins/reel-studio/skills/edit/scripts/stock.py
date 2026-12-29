"""Find Pexels stock videos and import one selected silent clip with source credit."""
import argparse
import datetime
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROVIDER = "https://www.pexels.com/"
API = "https://api.pexels.com/v1/videos/"
MAX_BYTES = 256 * 1024 * 1024
ORIENTATIONS = ("portrait", "landscape", "square")


def _media_url(url):
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.username is not None or parsed.port not in (443, None)
            or not (host in {"videos.pexels.com", "static-videos.pexels.com", "player.vimeo.com"}
                    or host.endswith(".vimeocdn.com"))):
        raise ValueError("Unsupported Pexels delivery host")
    return url


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.has_header("Authorization"):
            raise ValueError("Refusing to redirect the authenticated API request")
        return super().redirect_request(req, fp, code, msg, headers, _media_url(newurl))


def _open(url, key=None):
    req = urllib.request.Request(url, headers={"User-Agent": "ReelStudio-Codex/stock"})
    if key:
        req.add_unredirected_header("Authorization", key)
    try:
        return urllib.request.build_opener(_Redirects()).open(req, timeout=30)
    except urllib.error.HTTPError as error:
        raise ValueError(f"Pexels HTTP {error.code}. Check API access and rate limits.") from None
    except urllib.error.URLError:
        raise ValueError("Pexels connection failed") from None


def _api(path):
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key or any(not 33 <= ord(c) <= 126 for c in key):
        raise ValueError("Set PEXELS_API_KEY in the process environment")
    with _open(API + path, key) as response:
        return json.loads(response.read(4 * 1024 * 1024))


def _credit(video):
    author = video["user"]
    return dict(id=video["id"], video=video["url"], duration=video["duration"],
                creator=author["name"], profile=author["url"],
                credit=f"Video by {author['name']} on Pexels",
                license=PROVIDER + "license/")


def search(query, orientation=None, limit=8):
    if not query.strip() or not 1 <= limit <= 40:
        raise ValueError("Supply a query and a limit of 1–40 clips")
    params = dict(query=query.strip(), per_page=limit)
    if orientation is not None:
        if orientation not in ORIENTATIONS:
            raise ValueError("Unknown orientation")
        params["orientation"] = orientation
    videos = _api("search?" + urllib.parse.urlencode(params))["videos"]
    return dict(provider=PROVIDER, results=[
        dict(_credit(video), width=video["width"], height=video["height"]) for video in videos
    ])


def _select(video, max_side):
    candidates = []
    for item in video["video_files"]:
        if item.get("file_type") != "video/mp4" or item.get("quality") == "hls":
            continue
        w, h = item.get("width"), item.get("height")
        if w and h and 0 < min(w, h) <= max(w, h) <= max_side:
            candidates.append(item)
    if not candidates:
        raise ValueError("No compatible MP4 under --max-side. Try a larger limit or another video.")
    return max(candidates, key=lambda x: x["width"] * x["height"])


def _fetch(url, dest):
    with _open(_media_url(url)) as source, dest.open("xb") as target:
        length = source.headers.get("Content-Length")
        if length and int(length) > MAX_BYTES:
            raise ValueError("Selected video exceeds 256 MiB")
        while True:
            chunk = source.read(1024 * 256)
            if not chunk:
                break
            if target.tell() + len(chunk) > MAX_BYTES:
                raise ValueError("Selected video exceeds 256 MiB")
            target.write(chunk)
        if length and int(length) != target.tell():
            raise ValueError("Incomplete stock transfer")


def download(video_id, output, max_side=1920):
    """Fetch current file information by Pexels ID. Keep signed stream URLs out of metadata."""
    dest = Path(output).expanduser().absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"Choose a new directory: {dest}")
    if type(video_id) is not int or video_id < 1 or not 64 <= max_side <= 4096:
        raise ValueError("Choose a positive video ID and a longest edge of 64–4096 px")
    video = _api(f"videos/{video_id}")
    if video["id"] != video_id:
        raise ValueError("Mismatched Pexels response")
    variant = _select(video, max_side)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        raw = Path(temp) / "incoming.mp4"
        clip = Path(temp) / "clip.mp4"
        _fetch(variant["link"], raw)
        # Demux local ISO BMFF only. Strip audio, chapters, metadata and additional streams.
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-xerror",
                        "-protocol_whitelist", "file", "-f", "mov", "-i", str(raw),
                        "-map", "0:V:0", "-an", "-map_metadata", "-1", "-map_chapters", "-1",
                        "-c:v", "copy", "-movflags", "+faststart", str(clip)],
                       check=True, timeout=90)
        probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                         "-of", "json", str(clip)], timeout=15)
        streams = json.loads(probe)["streams"]
        if len(streams) != 1 or streams[0]["codec_type"] != "video" or not clip.stat().st_size:
            raise ValueError("No usable silent video")
        receipt = dict(_credit(video), provider=PROVIDER, file="clip.mp4", file_id=variant["id"],
                       width=streams[0]["width"], height=streams[0]["height"],
                       imported=datetime.datetime.now(datetime.timezone.utc).isoformat())
        metadata = Path(temp) / "credit.json"
        metadata.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        dest.mkdir()
        metadata.rename(dest / metadata.name)
        clip.rename(dest / clip.name)
    return dict(receipt, output=str(dest / "clip.mp4"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    find = modes.add_parser("search", help="List metadata only")
    find.add_argument("query")
    find.add_argument("--orientation", choices=ORIENTATIONS)
    find.add_argument("--limit", type=int, default=8)
    get = modes.add_parser("download", help="Download one selected video from Pexels")
    get.add_argument("id", type=int)
    get.add_argument("--out", "-o", required=True, type=Path)
    get.add_argument("--max-side", default=1920, type=int)
    args = parser.parse_args()
    try:
        if args.action == "search":
            result = search(args.query, args.orientation, args.limit)
        else:
            result = download(args.id, args.out, args.max_side)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
