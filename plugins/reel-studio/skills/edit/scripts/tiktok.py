"""Plan a TikTok inbox upload or check the status of a posting request."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

from project import media_info

MIME = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
BASE = "/v2/post/publish/"
CHUNK = 10_000_000


def api(endpoint, payload=None):
    token = os.environ.get("REEL_TIKTOK_TOKEN", "")
    if not token or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError("Set REEL_TIKTOK_TOKEN to the authorized access token")
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8"}
    conn = http.client.HTTPSConnection("open.tiktokapis.com", timeout=40)
    try:
        if payload is None:
            conn.request("GET", endpoint, headers=headers)
        else:
            conn.request("POST", BASE + endpoint, json.dumps(payload).encode(), headers)
        reply = conn.getresponse()
        data = json.loads(reply.read(1_000_000))
        code = data["error"]["code"]
        if reply.status != 200 or code != "ok":
            label = code if isinstance(code, str) and re.fullmatch("[a-z_]{1,80}", code) else "error"
            raise ValueError(f"TikTok HTTP {reply.status} ({label}). Check permissions and limits.")
        if not isinstance(data.get("data"), dict):
            raise ValueError("TikTok returned no data")
        return data["data"]
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        raise ValueError("Could not verify TikTok response. Check status before retrying.") from None
    finally:
        conn.close()


def profile():
    account = api("/v2/user/info/?fields=open_id,display_name").get("user")
    if not isinstance(account, dict) or not account.get("open_id"):
        raise ValueError("Could not verify the authorized profile")
    return {"open_id": account["open_id"], "display_name": account.get("display_name")}


def inspect(path):
    if path.suffix.lower() not in MIME or not path.is_file():
        raise ValueError("Choose a local MP4, MOV or WebM export")
    size = path.stat().st_size
    if not 0 < size <= 4_000_000_000:
        raise ValueError("Choose a non-empty export up to 4 GB")
    meta = media_info(path)
    return {"file": path.name, "bytes": size, "duration": meta["duration"],
            "width": meta["width"], "height": meta["height"]}


def source_info(size):
    # TikTok folds the remainder into the last full chunk. A single chunk
    # must describe the entire file even when it exceeds our preferred size.
    count = max(1, size // CHUNK)
    return {"source": "FILE_UPLOAD", "video_size": size, "total_chunk_count": count,
            "chunk_size": CHUNK if count > 1 else size}


def transfer(url, stream, mime, source):
    try:
        target = urlsplit(url)
        if (target.scheme != "https" or target.hostname != "open-upload.tiktokapis.com"
                or target.port not in (443, None) or target.username is not None
                or target.fragment or not target.path or not target.query):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Unexpected TikTok transfer URL. No file was sent.") from None
    size, chunk = source["video_size"], source["chunk_size"]
    for i in range(source["total_chunk_count"]):
        start = i * chunk
        final = i == source["total_chunk_count"] - 1
        end = size if final else start + chunk
        buf = stream.read(end - start)
        if len(buf) != end - start:
            raise ValueError("Source file changed during upload")
        headers = {"Content-Type": mime, "Content-Length": str(len(buf)),
                   "Content-Range": f"bytes {start}-{end-1}/{size}"}
        conn = http.client.HTTPSConnection(target.hostname, timeout=180)
        try:
            # The signed transfer URL is sufficient. Never forward the bearer token.
            conn.request("PUT", target.path + "?" + target.query, buf, headers)
            reply = conn.getresponse()
            if reply.status != (201 if final else 206):
                raise ValueError(f"Unexpected TikTok transfer status {reply.status}. Check the publish ID.")
        except (OSError, UnicodeError, http.client.HTTPException):
            raise ValueError("Transfer interrupted. Check the publish ID before retrying.") from None
        finally:
            conn.close()


def status(publish_id):
    data = api("status/fetch/", {"publish_id": publish_id})
    state = data.get("status")
    if state not in ("PROCESSING_UPLOAD", "PROCESSING_DOWNLOAD", "SEND_TO_USER_INBOX",
                     "PUBLISH_COMPLETE", "FAILED"):
        raise ValueError("Unrecognized TikTok status. Verify the post in TikTok.")
    result = {"publish_id": publish_id, "status": state}
    if state == "FAILED":
        result["reason"] = data.get("fail_reason")
    if state == "PUBLISH_COMPLETE":
        result["public_post_ids"] = data.get("publicaly_available_post_id", [])
    return result


def upload(path, post=None):
    with path.open("rb") as stream:
        source = source_info(os.fstat(stream.fileno()).st_size)
        payload = {"source_info": source}
        endpoint = "inbox/video/init/"
        if post is not None:
            endpoint = "video/init/"
            payload["post_info"] = post
        task = api(endpoint, payload)
        publish_id = task.get("publish_id")
        if not isinstance(publish_id, str) or not re.fullmatch(r"[a-zA-Z0-9._~-]{1,64}", publish_id):
            raise ValueError("No valid TikTok publish ID returned")
        print("TikTok publish ID " + publish_id, flush=True, file=sys.stderr)
        transfer(task.get("upload_url"), stream, MIME[path.suffix.lower()], source)
    for i in range(5):
        if i:
            time.sleep(5)
        result = status(publish_id)
        if not result["status"].startswith("PROCESSING"):
            break
    return result


def draft(path, confirm=None):
    preview = inspect(path)
    if confirm is None:
        return dict(preview, dry_run=True, destination="TikTok inbox draft")
    if confirm != profile()["open_id"]:
        raise ValueError("The token belongs to a different account. No video sent.")
    return upload(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("profile", help="Read the authorized profile online")
    check = sub.add_parser("status", help="Read current processing status online")
    check.add_argument("publish_id")
    send = sub.add_parser("draft", help="Preview locally by default")
    send.add_argument("video", type=Path)
    send.add_argument("--confirm-upload", metavar="OPEN_ID", help="Send to this TikTok inbox")
    args = parser.parse_args(argv)
    try:
        if args.action == "profile":
            result = profile()
        elif args.action == "status":
            result = status(args.publish_id)
        else:
            result = draft(args.video, args.confirm_upload)
        print(json.dumps(result, ensure_ascii=False))
        return 1 if result.get("status") == "FAILED" else 0
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
