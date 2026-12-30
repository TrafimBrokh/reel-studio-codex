"""Save a social post or a local study from the media library as a project reference."""
import argparse
import json
import os
import re
import tempfile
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


def _read_study(sidecar):
    from footage_records import load_record, verified_file
    from footage_video import inspect_video

    record = load_record(sidecar)
    if record["kind"] != "reference":
        raise ValueError("Choose a study from reference-clips")
    media = None
    if record["file"] is not None:
        media = verified_file(sidecar, record)
        info = inspect_video(media)
        if info["codec"] != "h264" or any(info[k] != record[k] for k in ("width", "height", "duration")):
            raise ValueError("Expected the recorded silent H.264 video")
    return record, media


def dispatch(args):
    study = getattr(args, "study", None)
    if (args.url is None) == (study is None):
        raise ValueError("Choose either a social post URL or --study")
    if study is not None and (args.local is not None or args.video_url is not None):
        raise ValueError("--study cannot be combined with --local or --video-url")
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
    url, local, note = args.url, args.local, args.note
    if study is not None:
        record, local = _read_study(study)
        url = record["url"]
        if note is None:
            note = record["note"]
    data["referenceLinks"] = with_reference(data, url, note=note or "", replace=args.replace)
    item = data["referenceLinks"][-1]
    if study is not None:
        item.update(studyOnly=True, studyId=record["id"])
        for key in ("title", "creator", "views", "tags", "duration"):
            if record[key] not in ("", None, []):
                item[key] = record[key]
    downloaded = None
    try:
        if args.video_url:
            from stream_import import fetch_source
            downloaded, = fetch_source(args.video_url, out.parent, allowed_hosts=args.allow_host,
                                       max_files=1, max_bytes=args.max_mib * 1024**2)
            local = downloaded
        if local:
            local = local.expanduser().resolve(strict=True)
            if study is None and media_info(local)["kind"] != "video":
                raise ValueError("Choose a video original")
            item["path"] = os.path.relpath(local, out.parent)
        encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=out.parent, mode="w", encoding="utf-8") as file:
            file.write(encoded)
            file.flush()
            os.link(file.name, out)  # Publish a complete, private file without replacing an existing project.
    except Exception:
        if downloaded:
            downloaded.unlink(missing_ok=True)
        raise
    return {"project": str(out), "reference": item}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("url", nargs="?", help="Instagram, TikTok or YouTube post link")
    parser.add_argument("--study", type=Path, help="Local reference-clips/ID.info.json instead of a URL")
    parser.add_argument("--note", help="Add a note or override the library note in this copy")
    parser.add_argument("--replace", action="store_true", help="Replace the existing link metadata in the copy")
    parser.add_argument("--project", type=Path, help="Copy this v2 project and add the reference")
    parser.add_argument("--out", type=Path, required=True)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--local", type=Path, help="Your own original video")
    choice.add_argument("--video-url", help="Separate approved HTTPS link to your music-free original video")
    parser.add_argument("--allow-host", action="append", default=[], help="Exact original media host")
    parser.add_argument("--max-mib", type=int, default=2048)
    run_cli(parser, dispatch, argv)


if __name__ == "__main__":
    main()
