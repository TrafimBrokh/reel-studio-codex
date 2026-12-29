"""Read Instagram comments and preview or approve one public reply, hide or show action."""
import argparse
import json
from urllib.parse import urlencode

from instagram import numeric, request

FIELDS = ("id", "timestamp", "username", "text", "hidden", "like_count")


def listing(target, replies=False, pages=1):
    """Only reuse cursor values, never request or return provider-supplied paging URLs."""
    target = numeric(target)
    if not 1 <= pages <= 20:
        raise ValueError("Choose 1–20 pages")
    edge = "replies" if replies else "comments"
    query = {"fields": ",".join(FIELDS), "limit": 50}
    rows, seen = [], set()
    for _ in range(pages):
        result = request(target + "/" + edge + "?" + urlencode(query), user=True)
        data = result.get("data")
        if not isinstance(data, list):
            raise ValueError("Invalid Instagram comment list")
        for item in data:
            if not isinstance(item, dict):
                raise ValueError("Invalid Instagram comment")
            cid = numeric(item.get("id"))
            if cid not in seen:
                rows.append({key: item[key] for key in FIELDS if key in item})
                seen.add(cid)
        paging = result.get("paging") or {}
        more = isinstance(paging, dict) and bool(paging.get("next"))
        if not more:
            break
        cursors = paging.get("cursors")
        after = cursors.get("after") if isinstance(cursors, dict) else None
        if not isinstance(after, str) or not after or after == query.get("after"):
            break
        query["after"] = after
    return {"target": target, edge: rows, "has_more": more}


def action(mode, media, comment, message=None, confirm=None):
    if mode not in ("reply", "hide", "show"):
        raise ValueError("Choose reply, hide or show")
    plan = {"action": mode, "media_id": numeric(media), "comment_id": numeric(comment)}
    if mode == "reply":
        if not isinstance(message, str) or not message.strip() or len(message) > 2200:
            raise ValueError("Supply a public reply of 1–2200 characters")
        plan["message"] = message
    elif message is not None:
        raise ValueError("Only a reply takes a message")
    if confirm is None:
        return dict(plan, dry_run=True)
    if confirm != comment:
        raise ValueError("Confirmation must match the target comment ID")
    current = request(comment + "?fields=id,media,hidden,parent_id", user=True)
    source = current.get("media")
    if current.get("id") != comment or not isinstance(source, dict) or source.get("id") != media:
        raise ValueError("Could not verify the comment belongs to this Instagram post")
    if mode == "reply":
        if current.get("parent_id"):
            raise ValueError("Reply to the top-level comment")
        reply = request(comment + "/replies", {"message": message}, user=True)
        try:
            return dict(plan, reply_id=numeric(reply.get("id")))
        except ValueError:
            raise ValueError("Reply status uncertain. Check the thread before retrying.") from None
    hidden = mode == "hide"
    if current.get("hidden") is hidden:
        return dict(plan, changed=False, hidden=hidden)
    result = request(comment, {"hide": str(hidden).lower()}, user=True)
    if result.get("success") is not True:
        raise ValueError("Visibility update unconfirmed. Read the comment before retrying.")
    return dict(plan, changed=True, hidden=hidden)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = cli.add_subparsers(dest="command", required=True)
    for name in ("list", "replies"):
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("target", metavar="MEDIA_ID" if name == "list" else "COMMENT_ID")
        p.add_argument("--pages", type=int, default=1)
    for name in ("reply", "hide", "show"):
        p = sub.add_parser(name, allow_abbrev=False)
        p.add_argument("media_id")
        p.add_argument("comment_id")
        if name == "reply":
            p.add_argument("--message", required=True)
        p.add_argument("--confirm-" + name, dest="confirm", metavar="COMMENT_ID",
                       help="Apply this action online. Omit for an offline preview.")
    args = cli.parse_args(argv)
    try:
        if args.command in ("list", "replies"):
            result = listing(args.target, args.command == "replies", args.pages)
        else:
            result = action(args.command, args.media_id, args.comment_id,
                            getattr(args, "message", None), args.confirm)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except ValueError as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
