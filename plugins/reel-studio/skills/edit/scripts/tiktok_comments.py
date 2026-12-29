"""Preview or fetch public comments and reply to one on an owned TikTok video."""
import argparse
import hashlib
import http.client
import json
import os
import re
from urllib.parse import urlencode


def request(params, *, reply=False):
    token = os.environ.get("REEL_TIKTOK_BUSINESS_TOKEN", "")
    if not re.fullmatch(r"[!-~]{1,4096}", token):
        raise ValueError("Configure REEL_TIKTOK_BUSINESS_TOKEN for the authorized account")
    headers = {"Access-Token": token}
    base = "/open_api/v1.3/business/comment/"
    conn = http.client.HTTPSConnection("business-api.tiktok.com", timeout=30)
    failure = "Could not verify TikTok Business response. Check the thread before retrying."
    try:
        if reply:
            headers["Content-Type"] = "application/json"
            conn.request("POST", base + "reply/create/", json.dumps(params).encode(), headers)
        else:
            conn.request("GET", base + "list/?" + urlencode(params), headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"TikTok Business HTTP {response.status}. Check the thread before retrying.")
        result = json.loads(response.read(1_000_000))
        if (not isinstance(result, dict) or type(result.get("code")) is not int
                or result["code"] != 0 or not isinstance(result.get("data"), dict)):
            raise ValueError(failure)
        return result["data"]
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError(failure) from None
    finally:
        conn.close()


def comments(args):
    if not re.fullmatch(r"[a-zA-Z0-9._~+/-]{1,256}={0,2}", args.account):
        raise ValueError("Provide the account open_id from TikTok Business authorization")
    if not re.fullmatch(r"[0-9]{1,32}", args.video):
        raise ValueError("Choose an owned TikTok video ID")
    ids = dict(business_id=args.account, video_id=args.video)
    if args.action == "list":
        if not 1 <= args.limit <= 30 or args.cursor < 0:
            raise ValueError("Choose a limit from 1 to 30 and a nonnegative cursor")
        params = dict(ids, status="PUBLIC", max_count=args.limit, cursor=args.cursor)
        if not args.fetch:
            return dict(dryRun=True, query=params)
        page = request(params)
        fields = ("comment_id", "parent_comment_id", "display_name", "text", "create_time")
        rows = page.get("comments")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Unexpected TikTok comment list")
        return {"videoId": args.video, "nextCursor": page.get("cursor") if page.get("has_more") else None,
                "comments": [{k: row[k] for k in fields if k in row} for row in rows]}

    if not re.fullmatch(r"[0-9]{1,32}", args.comment):
        raise ValueError("Provide a numeric comment ID")
    if not args.text.strip() or len(args.text) > 1200:
        raise ValueError("Write a nonempty reply of at most 1200 characters")
    body = dict(ids, comment_id=args.comment, text=args.text)
    confirmation = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:20]
    if args.confirm_reply is None:
        return dict(dryRun=True, reply=body, confirmation=confirmation)
    if args.confirm_reply != confirmation:
        raise ValueError("Reply or target changed. Preview the reply again.")
    # The write endpoint also supports mentions on other accounts. Restrict
    # this integration to a visible parent confirmed by the owned-video API.
    page = request(dict(ids, status="PUBLIC", comment_ids=json.dumps([args.comment])))
    rows = page.get("comments")
    if not isinstance(rows, list) or not any(
            isinstance(row, dict) and str(row.get("comment_id")) == args.comment
            and str(row.get("video_id")) == args.video and not row.get("parent_comment_id")
            for row in rows):
        raise ValueError("Could not verify this top-level comment on the owned video. No reply sent.")
    result = request(body, reply=True)
    reply_id = str(result.get("comment_id"))
    if not re.fullmatch("[0-9]{1,32}", reply_id) or reply_id == args.comment:
        raise ValueError("No new reply ID returned. Check the thread before retrying.")
    return dict(videoId=args.video, parentId=args.comment, replyId=reply_id)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    listing = sub.add_parser("list", allow_abbrev=False)
    reply = sub.add_parser("reply", allow_abbrev=False)
    for action in (listing, reply):
        action.add_argument("account", help="TikTok Business open_id")
        action.add_argument("video", help="Owned video ID")
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--cursor", type=int, default=0)
    listing.add_argument("--fetch", action="store_true", help="Request a page of public comments")
    reply.add_argument("comment", help="Top-level comment ID")
    reply.add_argument("--text", required=True)
    reply.add_argument("--confirm-reply", help="Post this exact reply using its preview confirmation")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(comments(args), ensure_ascii=False))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
