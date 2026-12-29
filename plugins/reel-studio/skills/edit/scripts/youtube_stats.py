"""Preview or fetch public video counters for up to 50 YouTube video IDs."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import youtube_api as yt


def count(stats, field):
    return int(stats[field]) if stats.get(field) is not None else None


def report(args):
    ids = list(dict.fromkeys(yt.video_id(value) for value in args.ids))
    if len(ids) > 50:
        raise ValueError("Request up to 50 distinct videos per report")
    if not args.fetch:
        return {"dryRun": True, "videoIds": ids}
    if args.out and (args.out.exists() or args.out.is_symlink()):
        raise ValueError("Choose a fresh report filename")
    data = yt.api("videos", {"part": "snippet,statistics", "id": ",".join(ids),
                              "fields": "items(id,snippet(title,publishedAt,channelId),"
                                        "statistics(viewCount,likeCount,commentCount))"})
    items = {v["id"]: v for v in data.get("items", [])}
    rows = []
    for key in ids:
        if key not in items:
            continue
        entry = items[key]
        snippet, stats = entry.get("snippet", {}), entry.get("statistics", {})
        views = count(stats, "viewCount")
        likes = count(stats, "likeCount")
        comments = count(stats, "commentCount")
        rate = None
        if views and likes is not None and comments is not None:
            rate = round(100 * (likes + comments) / views, 3)
        rows.append({"videoId": key, "title": snippet.get("title"),
                     "channelId": snippet.get("channelId"), "publishedAt": snippet.get("publishedAt"),
                     "views": views, "likes": likes, "comments": comments,
                     "likesPlusCommentsPer100Views": rate})
    rows.sort(key=lambda r: r["views"] if r["views"] is not None else -1, reverse=True)
    data = {"fetchedAt": datetime.now(timezone.utc).isoformat(),
            "missingIds": [k for k in ids if k not in items], "videos": rows}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("ids", nargs="+", help="Video IDs in YouTube watch URLs")
    parser.add_argument("--out", type=Path, help="Optional fresh JSON report path")
    parser.add_argument("--fetch", action="store_true", help="Query the YouTube Data API")
    yt.run(parser, report)


if __name__ == "__main__":
    main()
