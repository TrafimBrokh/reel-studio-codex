"""List and import Dropbox media or send an approved export to a new path."""
import argparse
import json
from pathlib import Path, PurePosixPath

from transfer_http import MIB, export_size, fresh_media, metadata, request, run_cli

API = "api.dropboxapi.com"
CONTENT = "content.dropboxapi.com"
BASE = "/2/files/"
CHUNK = 8 * MIB


def remote_path(value):
    if (not value.startswith("/") or not value.isprintable() or "\\" in value or
            any(item in ("", ".", "..") for item in value[1:].split("/"))):
        raise ValueError("Use an absolute Dropbox path, for example /Clips/take.mov")
    return value


def list_page(folder, cursor):
    if cursor:
        route, data = "list_folder/continue", {"cursor": cursor}
    else:
        route = "list_folder"
        data = {"path": "" if folder == "/" else remote_path(folder), "limit": 100}
    with request(API, "POST", BASE + route, json.dumps(data).encode(),
                 {"Content-Type": "application/json"}) as response:
        result = metadata(response)
    fields = (".tag", "name", "path_display", "size", "server_modified")
    page = {"entries": [{k: entry[k] for k in fields if k in entry}
                        for entry in result["entries"]]}
    if result["has_more"]:
        page["cursor"] = result["cursor"]
    return page


def download(source, out, max_mib):
    headers = {"Dropbox-API-Arg": json.dumps({"path": remote_path(source)})}
    with fresh_media(out, max_mib) as copy:
        with request(CONTENT, "POST", BASE + "download", headers=headers) as response:
            copy(response)
    return {"imported": str(out), "bytes": out.stat().st_size}


def send(route, params, chunk):
    headers = {"Content-Type": "application/octet-stream",
               "Dropbox-API-Arg": json.dumps(params, ensure_ascii=True)}
    with request(CONTENT, "POST", BASE + route, chunk, headers) as response:
        if route != "upload_session/append_v2":
            return metadata(response)


def read_chunk(stream, remaining):
    length = min(CHUNK, remaining)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("The export changed during upload")
    return data


def upload(video, target, allowed):
    size = export_size(video)
    if PurePosixPath(remote_path(target)).suffix.lower() != video.suffix.lower():
        raise ValueError("Keep the video extension in --to")
    if not allowed:
        return {"preview": True, "file": video.name, "bytes": size, "destination": target}
    commit = {"path": target, "mode": "add", "autorename": False, "strict_conflict": True}
    with video.open("rb") as stream:
        first = read_chunk(stream, size)
        if size <= CHUNK:
            saved = send("upload", commit, first)
        else:
            session = send("upload_session/start", {"close": False}, first)
            cursor = {"session_id": session["session_id"], "offset": len(first)}
            while size - cursor["offset"] > CHUNK:
                chunk = read_chunk(stream, size - cursor["offset"])
                send("upload_session/append_v2", {"cursor": cursor, "close": False}, chunk)
                cursor["offset"] += len(chunk)
            saved = send("upload_session/finish", {"cursor": cursor, "commit": commit},
                         read_chunk(stream, size - cursor["offset"]))
    if not saved.get("id") or saved.get("size") != size:
        raise ValueError("Unconfirmed upload. Check Dropbox before retrying.")
    return {key: saved[key] for key in ("id", "size", "path_display") if key in saved}


def dispatch(args):
    if args.command == "list":
        return list_page(args.folder, args.cursor)
    if args.command == "import":
        return download(args.source, args.out, args.max_mib)
    return upload(args.video, args.to, args.allow_upload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    ls = commands.add_parser("list")
    page = ls.add_mutually_exclusive_group()
    page.add_argument("--folder", default="/")
    page.add_argument("--cursor", help="cursor from a prior listing")
    get = commands.add_parser("import")
    get.add_argument("source")
    get.add_argument("--out", type=Path, required=True)
    get.add_argument("--max-mib", type=int, default=2048)
    put = commands.add_parser("upload", allow_abbrev=False)
    put.add_argument("video", type=Path)
    put.add_argument("--to", required=True, help="Full new Dropbox path including filename")
    put.add_argument("--allow-upload", action="store_true", help="Send this file to Dropbox")
    run_cli(parser, dispatch, argv)


if __name__ == "__main__":
    main()
