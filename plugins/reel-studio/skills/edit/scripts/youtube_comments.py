"""List top-level comments, draft replies or preview a moderation action."""
import argparse
import re

import youtube_api as yt


def threads(args):
    if not 1 <= args.limit <= 100:
        raise ValueError("Choose 1 to 100 comments per page")
    query = {"part": "snippet", "videoId": yt.video_id(args.video), "maxResults": args.limit,
             "textFormat": "plainText", "order": "time", "moderationStatus": args.status}
    if args.page:
        query["pageToken"] = args.page
    if not args.fetch:
        return {"dryRun": True, "query": query}
    page = yt.api("commentThreads", query)
    items = []
    for thread in page.get("items", []):
        parent = thread["snippet"]["topLevelComment"]
        comment = parent["snippet"]
        items.append({"commentId": parent["id"], "author": comment.get("authorDisplayName"),
                      "text": comment["textDisplay"], "publishedAt": comment.get("publishedAt"),
                      "canReply": thread["snippet"].get("canReply"),
                      "replyCount": thread["snippet"].get("totalReplyCount")})
    return {"videoId": args.video, "nextPage": page.get("nextPageToken"), "comments": items}


def comments(args):
    if args.action == "list":
        return threads(args)
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,256}", args.comment):
        raise ValueError("Provide the original comment ID")
    if args.action == "reply":
        if not args.text.strip():
            raise ValueError("A reply cannot be empty")
        payload = {"snippet": {"parentId": args.comment, "textOriginal": args.text}}
        if not args.send:
            return {"dryRun": True, "reply": payload["snippet"]}
        result = yt.api("comments", {"part": "snippet"}, payload)
        if not result.get("id"):
            raise ValueError("No reply ID returned. Check the thread before retrying.")
        return {"replyId": result["id"], "parentId": args.comment}
    query = {"id": args.comment, "moderationStatus": args.status}
    if not args.send:
        return {"dryRun": True, "moderation": query}
    yt.api("comments/setModerationStatus", query, b"")
    return {"accepted": True, **query}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    listing = sub.add_parser("list", allow_abbrev=False)
    listing.add_argument("video", help="11-character video ID")
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--page", help="nextPage value from a previous result")
    statuses = ("published", "heldForReview")
    listing.add_argument("--status", choices=statuses, default="published")
    listing.add_argument("--fetch", action="store_true", help="Request this page from YouTube")
    reply = sub.add_parser("reply", allow_abbrev=False)
    moderate = sub.add_parser("moderate", allow_abbrev=False)
    for action in (reply, moderate):
        action.add_argument("comment", help="Top-level comment ID")
        action.add_argument("--send", action="store_true", help="Apply this action to YouTube")
    reply.add_argument("--text", required=True)
    moderate.add_argument("--status", choices=statuses, required=True)
    yt.run(parser, comments)


if __name__ == "__main__":
    main()
