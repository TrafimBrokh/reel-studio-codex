"""Save a social post reference and optionally pair it with an authorized video."""
import argparse
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from project import media_info, validate
from transfer_http import run_cli

MAX_LINKS = 200
INVALID = "Use an Instagram post, TikTok video or YouTube video HTTPS link"


def social_post(raw):
    """Derive identifiers locally. Never request the URL or store tracking parameters."""
    if (not isinstance(raw, str) or len(raw) > 4096 or not raw.isascii()
            or not raw.isprintable() or "\\" in raw or " " in raw):
        raise ValueError(INVALID)
    url = urlsplit(raw)
    if url.scheme != "https":
        raise ValueError(INVALID)
    host = url.netloc.lower()
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
        if url.path == "/watch" and host != "youtu.be":
            ids = parse_qs(url.query, max_num_fields=64).get("v", [])
            video = ids[0] if len(ids) == 1 else ""
        else:
            prefix = "/" if host == "youtu.be" else "/(?:shorts|embed|live)/"
            match = re.fullmatch(prefix + r"([\w-]{11})/?", url.path)
            video = match[1] if match else ""
        if re.fullmatch("[a-zA-Z0-9_-]{11}", video):
            return dict(platform="YouTube", postId=video,
                        url="https://www.youtube.com/watch?v=" + video,
                        playerUrl="https://www.youtube.com/embed/" + video)
    if host in ("instagram.com", "www.instagram.com"):
        match = re.fullmatch(r"/(?:[\w.]{1,30}/)?(p|reels?|tv)/([\w-]{1,64})/?", url.path)
        if match:
            kind = "reel" if match[1] == "reels" else match[1]
            return dict(platform="Instagram", postId=match[2],
                        url=f"https://www.instagram.com/{kind}/{match[2]}/")
    if host in ("tiktok.com", "www.tiktok.com", "m.tiktok.com"):
        match = re.fullmatch(r"/@([\w.]{1,32})/video/([0-9]{1,24})/?", url.path)
        if match:
            return dict(platform="TikTok", postId=match[2],
                        url=f"https://www.tiktok.com/@{match[1]}/video/{match[2]}",
                        playerUrl="https://www.tiktok.com/player/v1/" + match[2])
    if host in ("vm.tiktok.com", "vt.tiktok.com", "www.tiktok.com", "tiktok.com"):
        prefix = "/" if host.startswith(("vm.", "vt.")) else "/t/"
        token = re.fullmatch(prefix + r"([\w-]{3,64})/?", url.path)
        if token:
            return dict(platform="TikTok", url=f"https://{host}{prefix}{token[1]}/")
    raise ValueError(INVALID)


def with_reference(project, raw, path=None, note="", *, replace=False):
    item = social_post(raw)
    if not isinstance(note, str) or len(note) > 500 or "\0" in note:
        raise ValueError("Choose a note of at most 500 characters")
    if note.strip():
        item["note"] = note.strip()
    if path:
        item["path"] = path
    previous = project.get("referenceLinks", [])
    if not isinstance(previous, list) or not all(isinstance(row, dict) for row in previous):
        raise ValueError("Invalid referenceLinks")
    links = [row for row in previous if row.get("url") != item["url"]]
    if not replace and len(links) < len(previous):
        raise FileExistsError("Reference already saved. Use --replace to change the note or video.")
    if len(links) >= MAX_LINKS:
        raise ValueError(f"Keep up to {MAX_LINKS} saved links")
    return links + [item]


def dispatch(args):
    out = args.out.expanduser()
    out = out.parent.resolve() / out.name
    if out.suffix.lower() != ".json" or out.exists() or out.is_symlink():
        raise ValueError("Choose an unused project JSON output path")
    data = {"version": 2, "fps": 30, "clips": []}
    if args.project:
        source = args.project.expanduser().resolve(strict=True)
        data = json.loads(source.read_text(encoding="utf-8"))
        validate(data, source.parent, allow_empty=True)
        for group in ("clips", "referenceLinks"):
            for row in data.get(group, []):
                if not isinstance(row, dict):
                    raise ValueError("Expected project items")
                if row.get("path"):
                    row["path"] = os.path.relpath(source.parent / row["path"], out.parent)
    data["referenceLinks"] = with_reference(data, args.url, note=args.note, replace=args.replace)
    item = data["referenceLinks"][-1]
    downloaded = None
    local = args.local
    try:
        if args.video_url:
            from stream_import import fetch_source
            downloaded, = fetch_source(args.video_url, out.parent, allowed_hosts=args.allow_host,
                                       max_files=1, max_bytes=args.max_mib * 1024**2)
            local = downloaded
        if local:
            local = local.expanduser().resolve(strict=True)
            if media_info(local)["kind"] != "video":
                raise ValueError("Choose a video original")
            item["path"] = os.path.relpath(local, out.parent)
        out.parent.mkdir(parents=True, exist_ok=True)
        encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with out.open("x", encoding="utf-8") as file:
            file.write(encoded)
    except Exception:
        if downloaded:
            downloaded.unlink(missing_ok=True)
        raise
    return {"project": str(out), "reference": item}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("url", help="Instagram, TikTok or YouTube post link")
    parser.add_argument("--note", default="")
    parser.add_argument("--replace", action="store_true", help="Replace the existing link metadata in the copy")
    parser.add_argument("--project", type=Path, help="Copy this v2 project and add the reference")
    parser.add_argument("--out", type=Path, required=True)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--local", type=Path, help="Your own original video")
    choice.add_argument("--video-url", help="Separate approved HTTPS link to your original video")
    parser.add_argument("--allow-host", action="append", default=[], help="Exact original media host")
    parser.add_argument("--max-mib", type=int, default=2048)
    run_cli(parser, dispatch, argv)


if __name__ == "__main__":
    main()
