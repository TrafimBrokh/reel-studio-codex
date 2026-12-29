"""Plan or explicitly publish one hosted Reel through Meta's Facebook Login API."""
import argparse
import http.client
import ipaddress
import json
import os
import re
import sys
import time
from urllib.parse import urlencode, urlsplit


def numeric(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,31}", value):
        raise ValueError("Expected a numeric Instagram ID")
    return value


def public_host(url):
    # The local client never fetches the media URL. Meta must be able to read it.
    if not url or not url.isascii() or any(ord(c) <= 32 or ord(c) >= 127 for c in url):
        raise ValueError("Supply a public HTTPS video URL with escaped special characters")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (parts.scheme != "https" or parts.username is not None or parts.fragment
                or parts.port not in (None, 443) or not parts.path.strip("/")
                or not re.fullmatch(r"[a-z0-9-]+(?:[.][a-z0-9-]+)+", host)
                or host.endswith((".localhost", ".local", ".internal"))):
            raise ValueError
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip and not ip.is_global:
            raise ValueError
    except ValueError:
        raise ValueError("A public HTTPS video URL without credentials or fragment is required") from None
    return host


def request(path, fields=None, *, user=False):
    name = "REEL_IG_USER_TOKEN" if user else "REEL_IG_PAGE_TOKEN"
    token = os.environ.get(name, "")
    version = os.environ.get("REEL_META_VERSION", "")
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version):
        raise ValueError("Set REEL_META_VERSION to your supported Graph API version, e.g. v24.0")
    if not token or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError(f"Set {name} to the access token for this operation")
    headers = {"Authorization": "Bearer " + token}
    body = None
    if fields is not None:
        body = urlencode(fields).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    conn = http.client.HTTPSConnection("graph.facebook.com", timeout=40)
    try:
        conn.request("GET" if body is None else "POST", f"/{version}/{path}", body, headers)
        reply = conn.getresponse()
        if not 200 <= reply.status < 300:
            raise ValueError(f"Meta HTTP {reply.status}. Check permissions and media status.")
        result = json.loads(reply.read(1_000_000))
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError("Could not verify Meta response. Check status before retrying.") from None
    finally:
        conn.close()
    if not isinstance(result, dict) or "error" in result:
        raise ValueError("Meta rejected the request. Check account permissions and media status.")
    return result


def status(container):
    code = request(numeric(container) + "?fields=status_code").get("status_code")
    if code not in ("IN_PROGRESS", "FINISHED", "ERROR", "EXPIRED", "PUBLISHED"):
        raise ValueError("Unexpected status from Meta")
    return {"container": container, "status": code}


def submit(account, video, caption="", feed=False, confirm=None):
    account = numeric(account)
    host = public_host(video)
    if len(caption) > 2200:
        raise ValueError("Shorten the caption to at most 2200 characters")
    if confirm is None:
        return {"dry_run": True, "account": account, "video_host": host,
                "destination": "Reels and Feed" if feed else "Reels",
                "caption": caption}
    if account != confirm:
        raise ValueError("Publication confirmation must match the Instagram user ID")
    container = numeric(request(account + "/media", {
        "media_type": "REELS", "video_url": video,
        "caption": caption, "share_to_feed": str(feed).lower()
    }).get("id"))
    print(f"Meta container {container}. Checking processing status.", file=sys.stderr, flush=True)
    for attempt in range(6):
        if attempt:
            time.sleep(60)
        result = status(container)
        if result["status"] == "FINISHED":
            media_id = numeric(request(account + "/media_publish", {"creation_id": container}).get("id"))
            return {"account": account, "container": container, "media_id": media_id, "status": "PUBLISHED"}
        if result["status"] == "PUBLISHED":
            return result
        if result["status"] != "IN_PROGRESS":
            raise ValueError(f"Container {container} is {result['status']}. Nothing published by this run.")
    raise ValueError(f"Container {container} still processing. No publish request sent.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--account", help="Instagram professional user ID")
    mode.add_argument("--status", metavar="CONTAINER_ID", help="Read status online without publishing")
    parser.add_argument("--video-url", help="Public HTTPS video. Defaults to REEL_IG_VIDEO_URL")
    parser.add_argument("--caption", default="")
    parser.add_argument("--feed", action="store_true", help="Also include in the Feed")
    parser.add_argument("--confirm-publish", metavar="IG_USER_ID", help="Publish live to this ID")
    args = parser.parse_args(argv)
    try:
        if args.status is not None:
            if args.confirm_publish is not None or args.feed or args.video_url or args.caption:
                parser.error("--status only reads the specified container")
            result = status(args.status)
        else:
            result = submit(args.account, args.video_url or os.environ.get("REEL_IG_VIDEO_URL"),
                            args.caption, args.feed, args.confirm_publish)
        print(json.dumps(result, ensure_ascii=False))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
