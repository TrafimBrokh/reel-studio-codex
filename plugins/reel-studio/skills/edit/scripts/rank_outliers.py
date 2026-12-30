"""Rank local post metrics against each account's median.

Adapted from Aiden Johnston's Reel Studio (MIT). Uses only the standard library.
"""
import argparse
import csv
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def load_posts(src):
    with src.open(encoding="utf-8-sig", newline="") as stream:
        if src.suffix.lower() == ".csv":
            return list(csv.DictReader(stream))
        rows = json.load(stream)
    if isinstance(rows, dict):
        rows = rows.get("items", rows.get("posts"))
    if not isinstance(rows, list):
        raise ValueError("Expected a JSON array, an items/posts array, or a CSV file.")
    return rows


def count(value):
    """Treat hidden, missing, negative and abbreviated counts as unknown."""
    text = str(value).strip()
    return int(text) if text.isdecimal() and len(text) <= 20 else None


def canonical_url(value):
    """Keep a direct HTTPS post link without credentials, redirects or trackers."""
    if (not isinstance(value, str) or len(value) > 4096 or not value.isascii()
            or not value.isprintable() or " " in value or "\\" in value):
        return ""
    try:
        link = urlsplit(value)
        if link.scheme != "https":
            return ""
        host = link.netloc.lower()
        if host in ("instagram.com", "www.instagram.com", "m.instagram.com"):
            post = re.fullmatch(r"/(?:[\w.]{0,29}\w/)?(p|reels?|tv)/([\w-]{1,64})/?", link.path)
            if post:
                kind = "reel" if post[1] == "reels" else post[1]
                return f"https://www.instagram.com/{kind}/{post[2]}/"
        elif host in ("tiktok.com", "www.tiktok.com", "m.tiktok.com"):
            post = re.fullmatch(r"/@([\w.]{0,31}\w)/(video|photo)/([1-9][0-9]{0,23})/?", link.path)
            if post:
                return f"https://www.tiktok.com/@{post[1].lower()}/{post[2]}/{post[3]}"
        elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
            if host != "youtu.be" and link.path == "/watch":
                query = parse_qs(link.query, keep_blank_values=True, max_num_fields=64)
                ids = query.get("v", [])
                video = ids[0] if len(ids) == 1 else ""
            else:
                prefix = "/" if host == "youtu.be" else "/(?:shorts|embed|live)/"
                post = re.fullmatch(prefix + r"([\w-]{11})/?", link.path)
                video = post[1] if post else ""
            if re.fullmatch(r"[a-zA-Z0-9_-]{11}", video):
                return "https://www.youtube.com/watch?v=" + video
    except ValueError:
        # Malformed authorities or excessive query parameters in an export.
        return ""
    return ""


def post_keys(post, row):
    """Match aliases within one account, including Instagram /p/ and /reel/."""
    fields = [("id", row.get("id")), ("code", row.get("shortCode") or row.get("shortcode"))]
    url = canonical_url(post["url"])
    if url.startswith("https://www.instagram.com/"):
        fields.append(("code", url.rstrip("/").rsplit("/", 1)[1]))
    elif url:
        fields.append(("url", url))
    return {(post["ownerUsername"], field, str(value).strip()) for field, value in fields
            if type(value) in (str, int) and str(value).strip()}


def normalize(row, index):
    handle = row.get("ownerUsername") or row.get("handle") or row.get("username")
    if not isinstance(handle, str) or not handle.strip().lstrip("@"):
        return None
    likes = count(row.get("likesCount", row.get("likes")))
    comments = count(row.get("commentsCount", row.get("comments")))
    views = count(row.get("videoViewCount", row.get("views")))
    kind = str(row.get("type") or "unknown").lower()
    children = row.get("childPosts")
    if kind == "unknown" and isinstance(children, list) and len(children) > 1:
        kind = "carousel"
    # Trends checks malformed source links separately from missing links.
    raw = row.get("url")
    url = canonical_url(raw) or str(raw or "").split("?")[0].split("#")[0].strip()
    return {
        "row": index, "ownerUsername": handle.strip().lstrip("@").lower(),
        "url": url,
        "type": {"video": "reel", "sidecar": "carousel"}.get(kind, kind),
        "timestamp": row.get("timestamp"), "caption": row.get("caption"),
        "likesCount": likes, "commentsCount": comments, "views": views,
        "engagement": likes + comments if likes is not None and comments is not None else None,
    }


def rank(rows, args):
    groups, seen, dropped = defaultdict(list), set(), Counter()
    for i, row in enumerate(rows, 1):
        p = normalize(row, i) if isinstance(row, dict) else None
        if not p:
            dropped["missing handle"] += 1
            continue
        if p[args.metric] is None:
            dropped["missing or invalid metric"] += 1
            continue
        owner = p["ownerUsername"]
        p["url"] = canonical_url(p["url"])
        keys = post_keys(p, row)
        duplicate = bool(seen.intersection(keys))
        seen.update(keys)
        if duplicate:
            dropped["duplicate"] += 1
            continue
        groups[owner].append(p)

    scored = []
    for posts in groups.values():
        median = statistics.median(p[args.metric] for p in posts)
        if not median:
            dropped["zero account median"] += len(posts)
            continue
        for p in posts:
            p.update(metric=args.metric, handle_median=median, handle_post_count=len(posts),
                     low_confidence=len(posts) < args.min_posts, breakout=p[args.metric] / median)
            scored.append(p)

    picks, used = [], Counter()
    for p in sorted(scored, key=lambda x: -x["breakout"]):
        owner = p["ownerUsername"]
        if args.per_handle and used[owner] >= args.per_handle:
            continue
        used[owner] += 1
        p.update(rank=len(picks) + 1, breakout=round(p["breakout"], 3))
        picks.append(p)
        if len(picks) == args.top:
            break
    print(f"{len(rows)} rows, {len(scored)} scored, {len(picks)} picks. "
          f"Dropped by reason: {dict(dropped)}", file=sys.stderr)
    return picks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path, default=Path("marketing/research/picks.json"))
    parser.add_argument("--metric", choices=["engagement", "views", "likesCount"], default="engagement")
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--per-handle", type=int, help="Cap the number of picks from each account")
    parser.add_argument("--min-posts", type=int, default=3, help="Flag smaller samples")
    args = parser.parse_args()
    if min(args.top, args.min_posts, args.per_handle if args.per_handle is not None else 1) < 1:
        parser.error("Use positive limits.")
    try:
        picks = rank(load_posts(args.dataset), args)
        if not picks:
            parser.error("No valid comparisons. Check the columns and selected metric.")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(picks, file, ensure_ascii=False, indent=2)
            file.write("\n")
    except FileExistsError:
        parser.error("Output already exists. Choose a fresh --out path.")
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    print(args.out.resolve())


if __name__ == "__main__":
    main()
