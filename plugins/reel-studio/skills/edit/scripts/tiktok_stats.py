"""Preview or fetch public video counters for an authorized TikTok creator."""
import argparse
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import sys


COUNTERS = {"views": "view_count", "likes": "like_count",
            "comments": "comment_count", "shares": "share_count"}
ENDPOINT = "/v2/video/query/?fields=id," + ",".join(COUNTERS.values())


def query(ids):
    token = os.environ.get("REEL_TIKTOK_TOKEN", "")
    if not re.fullmatch(r"[!-~]+", token):
        raise ValueError("Set REEL_TIKTOK_TOKEN to the authorized access token with video.list")
    conn = http.client.HTTPSConnection("open.tiktokapis.com", timeout=40)
    try:
        conn.request("POST", ENDPOINT, json.dumps({"filters": {"video_ids": ids}}).encode(),
                     {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"TikTok HTTP {response.status}. Check permissions and limits.")
        body = json.loads(response.read(1_000_000))
        if body["error"]["code"] != "ok":
            raise ValueError("TikTok rejected this query. Check video IDs and video.list access.")
        rows = body["data"]["videos"]
        if not isinstance(rows, list):
            raise ValueError("Unexpected TikTok video list")
        return rows
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError,
            KeyError, TypeError, RecursionError):
        raise ValueError("Could not verify the TikTok response") from None
    finally:
        conn.close()


def report(args):
    ids = list(dict.fromkeys(args.ids))
    if not 1 <= len(ids) <= 20 or any(not re.fullmatch(r"[1-9][0-9]{0,19}", i) for i in ids):
        raise ValueError("Request 1–20 distinct numeric TikTok video IDs")
    if not args.fetch:
        return {"dryRun": True, "videoIds": ids}
    if args.out and (args.out.exists() or args.out.is_symlink()):
        raise ValueError("Choose a fresh report filename")
    rows = {}
    for video in query(ids):
        if not isinstance(video, dict) or video.get("id") not in ids or video["id"] in rows:
            raise ValueError("TikTok returned unexpected video IDs")
        row = {"videoId": video["id"]}
        for key, field in COUNTERS.items():
            value = video.get(field)
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("Invalid TikTok video counter")
            row[key] = value
        interactions = (row["likes"], row["comments"], row["shares"])
        row["interactionsPer100Views"] = (
            round(100 * sum(interactions) / row["views"], 3)
            if row["views"] and None not in interactions else None)
        rows[video["id"]] = row
    videos = [rows[key] for key in ids if key in rows]
    videos.sort(key=lambda r: r["views"] if r["views"] is not None else -1, reverse=True)
    data = {"fetchedAt": datetime.now(timezone.utc).isoformat(),
            "missingIds": [key for key in ids if key not in rows], "videos": videos}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
            file.write("\n")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("ids", nargs="+", help="Numeric video IDs from your TikTok posts")
    parser.add_argument("--out", type=Path, help="Optional fresh JSON report path")
    parser.add_argument("--fetch", action="store_true", help="Query the TikTok Display API")
    args = parser.parse_args()
    try:
        print(json.dumps(report(args), indent=2))
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
