"""Index authorized originals as silent B-roll or save a study in a private library."""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

import footage_records as records
from footage_labels import describe
from footage_source import direct_video
from footage_video import prepare_video
from reference_import import social_post
from transfer_http import MIB, run_cli


def check_request(args):
    has_file = bool(args.local or args.folder or args.video_url)
    if not 1 <= args.max_mib <= 10240:
        raise ValueError("Choose 1 to 10240 MiB per file")
    if args.kind == "reference" and not args.post:
        raise ValueError("Supply the public study link with --post")
    if args.kind == "video" and not has_file:
        raise ValueError("Supply --local, --folder or an approved --video-url")
    if bool(args.allow_host) != bool(args.video_url):
        raise ValueError("Use --allow-host only with a direct --video-url")
    if has_file:
        if args.confirm_original_audio and (args.rights != "owned" or args.video_url or args.kind != "video"):
            raise ValueError("Original sound is only for your own local video, without any music")
        if not (args.rights and args.creator.strip() and (args.confirm_silent or args.confirm_original_audio)):
            raise ValueError("Files need --creator, --rights and confirmation of audio status")
        if args.rights == "authorized" and not args.permission.strip():
            raise ValueError("Record the explicit grant and limits with --permission")
        if args.duration is not None:
            raise ValueError("Use --duration only for link-only studies")
    elif args.rights or args.confirm_silent or args.confirm_original_audio or args.permission or args.vision:
        raise ValueError("A link-only study cannot declare file permissions or request processing")
    if args.folder:
        if args.kind != "video" or args.post or args.subject or args.title or args.views is not None:
            raise ValueError("Use --folder for original videos without per-post fields or --subject")
    elif not args.subject:
        raise ValueError("Supply --subject as a short lowercase slug")
    return has_file


def draft(args, subject, has_file, title=""):
    """Validate metadata before any transfer. File values are replaced after inspection."""
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    key = f"{date}-{subject}-{secrets.token_hex(6)}"
    category = args.category or ("study" if args.kind == "reference" else "other")
    return records.validate(dict(
        version=1, id=key, subject=subject, kind=args.kind, category=category, tags=args.tag,
        title=title or args.title, creator=args.creator, views=args.views, note=args.note,
        url=social_post(args.post)["url"] if args.post else "",
        rights=args.rights or "study", permission=args.permission,
        file=key + ".mp4" if has_file else None, sha256="0" * 64 if has_file else None,
        bytes=1 if has_file else None, duration=1 if has_file else args.duration,
        width=2 if has_file else None, height=2 if has_file else None))


def check_original(path, limit):
    records.checked_directory(path.parent)
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError("Choose a nonempty regular file within --max-mib")
    if any(part.casefold() in {"reference-clips", "_inbox"} for part in path.resolve().parts):
        raise ValueError("Use the original outside the managed footage folders")


def publish(work, folder, files):
    """Expose the sidecar last. Roll back only our own newly linked files."""
    linked = []
    try:
        for name in files:
            src, dst = work / name, folder / name
            src.chmod(0o600)
            os.link(src, dst)
            linked.append((src, dst))
    except OSError:
        for src, dst in linked:
            if not dst.is_symlink() and dst.exists() and dst.samefile(src):
                dst.unlink()
        raise


def save(args, row, source=None, source_hash=None):
    folder = records.directory(args.library, row["kind"], create=True)
    metadata = row["id"] + ".info.json"
    files = []
    result = dict(id=row["id"], metadata=str(folder / metadata), file=None)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        work = Path(temp)
        if source is not None:
            limit = args.max_mib * MIB
            check_original(source, limit)
            video = work / row["file"]
            row["sourceHash"] = source_hash or records.fingerprint(source)[0]
            info = prepare_video(source, video, limit, original_audio=args.confirm_original_audio)
            row["sourceAudio"] = "creator-original" if info.get("hadAudio") else "silent"
            if records.fingerprint(source)[0] != row["sourceHash"]:
                raise ValueError("Original changed during ingest")
            for key in ("duration", "width", "height"):
                row[key] = info[key]
            row["sha256"], row["bytes"] = records.fingerprint(video)
            sheet = work / (row["id"] + ".jpg")
            row.update(describe(video, vision=args.vision, sheet=sheet))
            files.extend([video.name, sheet.name])
            result.update(file=str(folder / video.name), sheet=str(folder / sheet.name))
        row = records.validate(row)
        encoded = json.dumps(row, ensure_ascii=False, allow_nan=False, indent=2)
        (work / metadata).write_text(encoded + "\n", encoding="utf-8")
        publish(work, folder, [*files, metadata])
    return result


def import_folder(args):
    """One explicit, non-recursive pass. Verify known content before skipping it."""
    draft(args, "batch", True)
    source = records.checked_directory(args.folder.expanduser())
    folder = records.directory(args.library, "video")
    if not source.is_dir() or source == folder or folder in source.parents:
        raise ValueError("Select an original footage directory, separate from the catalog")
    known = {}
    for path in folder.glob("*.info.json"):
        if not records.ID.fullmatch(path.name[:-len(".info.json")]):
            continue
        row = records.load_record(path)
        if row.get("sourceHash"):
            known[row["sourceHash"]] = (path, row)
    report = dict(added=[], skipped=[], rejected=[])
    for path in sorted(source.iterdir()):
        if path.name.startswith(".") or path.suffix.casefold() not in {
                ".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
            continue
        try:
            check_original(path, args.max_mib * MIB)
            digest = records.fingerprint(path)[0]
            if digest in known:
                metadata, record = known[digest]
                records.verified_file(metadata, record)
                report["skipped"].append(dict(name=path.name, id=record["id"]))
                continue
            slug = re.sub("[^a-z0-9]+", "-", path.stem.casefold()).strip("-")[:60] or "clip"
            title = " ".join(path.stem.split())[:200]
            row = draft(args, slug, True, title)
            item = save(args, row, path, digest)
            report["added"].append(dict(name=path.name, **item))
            known[digest] = (Path(item["metadata"]), row)
        except (ValueError, OSError) as exc:
            report["rejected"].append(dict(name=path.name, reason=str(exc)))
    return report


def dispatch(args):
    has_file = check_request(args)
    args.library = args.library.expanduser().absolute()
    if args.folder:
        return import_folder(args)
    row = draft(args, args.subject, has_file)
    records.directory(args.library, args.kind)
    source = nullcontext(args.local.expanduser().absolute() if args.local else None)
    if args.video_url:
        source = direct_video(args.video_url, args.allow_host, args.max_mib * MIB)
    with source as path:
        return save(args, row, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("kind", choices=("video", "reference"))
    parser.add_argument("--library", type=Path, default=Path("marketing/assets"))
    parser.add_argument("--subject", help="Lowercase ASCII slug with hyphens, up to 60 characters")
    parser.add_argument("--category", type=str.casefold, choices=records.CATEGORIES)
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--post", help="Study or attribution link, parsed offline")
    parser.add_argument("--title", default="")
    parser.add_argument("--creator", default="")
    parser.add_argument("--views", type=int)
    parser.add_argument("--duration", type=float, help="Seconds for a link-only study")
    parser.add_argument("--note", default="")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--local", type=Path, help="One authorized local original without music")
    source.add_argument("--folder", type=Path, help="One pass over an authorized local drop folder")
    source.add_argument("--video-url", help="Approved direct HTTPS original, never a post or playlist")
    parser.add_argument("--allow-host", help="Exact permitted direct host")
    parser.add_argument("--max-mib", type=int, default=512, help="Per original and per output")
    parser.add_argument("--rights", choices=("owned", "authorized"))
    parser.add_argument("--permission", default="", help="Scope and limits of the grant")
    audio = parser.add_mutually_exclusive_group()
    audio.add_argument("--confirm-silent", action="store_true", help="Confirm every file has no audio stream")
    audio.add_argument("--confirm-original-audio", action="store_true",
                       help="Owned local video only, creator-recorded voice or ambience with no music")
    parser.add_argument("--vision", action="store_true", help="Add local macOS Vision labels and OCR")
    run_cli(parser, dispatch, argv)


if __name__ == "__main__":
    main()
