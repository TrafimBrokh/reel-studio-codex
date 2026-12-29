"""Preview a local export for YouTube. Pass --send to upload it once."""
import argparse
import os
from pathlib import Path
from urllib.parse import urlencode

import youtube_api as yt

MIME = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}


def publish(args):
    path = args.video.expanduser()
    mime = MIME.get(path.suffix.lower())
    if not mime or not path.is_file() or path.stat().st_size == 0:
        raise ValueError("Choose a non-empty local MP4, MOV or WebM export")
    title = args.title.strip()
    if not 1 <= len(title) <= 100 or len(args.description.encode("utf-8")) > 5000:
        raise ValueError("Title needs 1–100 characters and description up to 5000 bytes")
    if any(c in title + args.description for c in "<>"):
        raise ValueError("YouTube titles and descriptions cannot contain angle brackets")
    status = {"privacyStatus": args.privacy}
    if args.kids:
        status["selfDeclaredMadeForKids"] = args.kids == "yes"
    if args.synthetic:
        status["containsSyntheticMedia"] = args.synthetic == "yes"
    payload = {"snippet": {"title": title, "description": args.description}, "status": status}
    if not args.send:
        return {"dryRun": True, "file": path.name, "bytes": path.stat().st_size,
                "notifySubscribers": False, "metadata": payload}
    query = urlencode({"uploadType": "resumable", "part": "snippet,status",
                       "notifySubscribers": "false"})
    with path.open("rb") as stream:
        size = str(os.fstat(stream.fileno()).st_size)
        session = yt.request("POST", yt.UPLOAD + "?" + query, data=payload, session=True,
                             headers={"X-Upload-Content-Type": mime, "X-Upload-Content-Length": size})
        result = yt.request("PUT", session, data=stream,
                            headers={"Content-Type": mime, "Content-Length": size})
    if not result.get("id"):
        raise ValueError("No video ID returned. Check YouTube Studio before retrying.")
    return {"videoId": result["id"], "privacy": result.get("status", {}).get("privacyStatus"),
            "uploadStatus": result.get("status", {}).get("uploadStatus"),
            "url": "https://youtu.be/" + yt.video_id(result["id"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("video", type=Path)
    parser.add_argument("--title", required=True)
    parser.add_argument("--description", default="")
    parser.add_argument("--privacy", choices=("private", "unlisted", "public"), default="private")
    parser.add_argument("--kids", choices=("yes", "no"), help="Made for kids declaration")
    parser.add_argument("--synthetic", choices=("yes", "no"), help="Altered or synthetic media disclosure")
    parser.add_argument("--send", action="store_true", help="Upload to the OAuth token's YouTube channel")
    yt.run(parser, publish)


if __name__ == "__main__":
    main()
