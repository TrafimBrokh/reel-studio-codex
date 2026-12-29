"""List and import Google Drive files or send one approved Reel Studio export."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from transfer_http import export_size, fresh_media, metadata, request, run_cli

HOST = "www.googleapis.com"
FILES = "/drive/v3/files"
UPLOAD = "/upload" + FILES
FIELDS = "id,name,size,mimeType,modifiedTime"


def drive_id(value):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", value):
        raise ValueError("Use a Google Drive file or folder ID")
    return value


def list_page(folder, page):
    params = {"q": f"'{drive_id(folder)}' in parents and trashed = false",
              "pageSize": 100, "orderBy": "modifiedTime desc",
              "fields": f"nextPageToken,files({FIELDS})"}
    if page:
        params["pageToken"] = page
    with request(HOST, "GET", FILES + "?" + urlencode(params)) as response:
        return metadata(response)


def download(file_id, out, max_mib):
    with fresh_media(out, max_mib) as copy:
        with request(HOST, "GET", f"{FILES}/{drive_id(file_id)}?alt=media") as response:
            copy(response)
    return {"imported": str(out), "bytes": out.stat().st_size}


def upload(path, folder, allowed):
    size = export_size(path)
    details = {"name": path.name, "parents": [drive_id(folder)]}
    if not allowed:
        return {"preview": True, "bytes": size, "destination": details}
    mime = {".webm": "video/webm", ".mov": "video/quicktime"}.get(path.suffix.lower(), "video/mp4")
    headers = {"Content-Type": "application/json; charset=UTF-8",
               "X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)}
    params = urlencode({"uploadType": "resumable", "fields": FIELDS})
    with request(HOST, "POST", UPLOAD + "?" + params, json.dumps(details).encode(), headers) as res:
        try:
            loc = urlsplit(res.getheader("Location") or "")
        except ValueError:
            raise ValueError("Invalid Google upload session URI") from None
    if (loc.scheme != "https" or loc.netloc != HOST or loc.path != UPLOAD or loc.fragment
            or not parse_qs(loc.query).get("upload_id") or not loc.query.isascii()
            or not loc.query.isprintable() or " " in loc.query):
        raise ValueError("Unexpected Google upload session URI")
    with path.open("rb") as stream:
        headers = {"Content-Type": mime, "Content-Length": str(size)}
        with request(HOST, "PUT", UPLOAD + "?" + loc.query, stream, headers) as response:
            saved = metadata(response)
    if not saved.get("id") or int(saved.get("size", -1)) != size:
        raise ValueError("Unconfirmed upload. Check the destination before retrying.")
    return saved


def dispatch(args):
    if args.command == "list":
        return list_page(args.folder, args.page)
    if args.command == "import":
        return download(args.file_id, args.out, args.max_mib)
    return upload(args.video, args.folder, args.allow_upload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    ls = commands.add_parser("list")
    ls.add_argument("--folder", default="root")
    ls.add_argument("--page", help="nextPageToken from the previous page")
    get = commands.add_parser("import")
    get.add_argument("file_id")
    get.add_argument("--out", type=Path, required=True)
    get.add_argument("--max-mib", type=int, default=2048)
    put = commands.add_parser("upload", allow_abbrev=False)
    put.add_argument("video", type=Path)
    put.add_argument("--folder", required=True, help="Destination folder ID or root")
    put.add_argument("--allow-upload", action="store_true", help="Send this file to Google Drive")
    run_cli(parser, dispatch, argv)


if __name__ == "__main__":
    main()
