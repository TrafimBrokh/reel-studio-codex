"""Compare a proposed opening with measured past performance for the same channel."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import sqlite3
from statistics import median
import sys

import creator_library as lib

PLATFORMS = ("instagram", "youtube", "tiktok")
LIMIT = 500


def load_posts(path):
    reader = csv.DictReader(StringIO(lib.read_text(path)))
    fields = reader.fieldnames or []
    required = {"post", "hook", "topic", "views"}
    if (not required.issubset(fields) or len(fields) != len(set(fields)) or
            set(fields) - required - {"retention3", "archetype"}):
        raise ValueError("Use CSV columns post,hook,topic,views and optional retention3,archetype")
    results, seen = [], set()
    for i, row in enumerate(reader, 2):
        post = lib.clean(row.get("post"), 256)
        if post in seen or len(results) >= LIMIT or None in row:
            raise ValueError(f"Duplicate post, unexpected fields or too many rows at row {i}")
        seen.add(post)
        raw = lib.clean(row.get("views"), 16)
        if not raw.isascii() or not raw.isdigit():
            raise ValueError("Views must be a nonnegative integer")
        pct = row.get("retention3", "")
        rate = float(pct) if pct else None
        if rate is not None and not 0 <= rate <= 100:
            raise ValueError("retention3 is the measured percentage still watching at 3 seconds")
        results.append(dict(post=post, hook=lib.clean(row["hook"], 1000), topic=lib.clean(row["topic"], 500),
                            archetype=lib.clean(row.get("archetype", ""), 100, optional=True),
                            views=int(raw), retention3=rate))
    if not results:
        raise ValueError("Supply comparable posts including typical and weaker ones")
    return results


def remember(library, channel, platform, csv_path, window):
    if platform not in PLATFORMS:
        raise ValueError("Unknown platform")
    window = lib.clean(window, 160)
    rows = load_posts(csv_path)
    data = lib.card("performance", f"{platform} · {window}", lib.encode(rows), episode=platform,
                    origin=Path(csv_path).name, tags=[platform])
    return dict(lib.save(library, channel, [data])[0], posts=len(rows))


def compare(library, channel, platform, topic, *, proposed="", metric="views", snapshot=None, limit=5):
    if platform not in PLATFORMS or metric not in ("views", "retention3") or not 1 <= limit <= 20:
        raise ValueError("Check platform, metric or limit")
    topic = lib.clean(topic, 512)
    proposed = lib.clean(proposed, 1000, optional=True)
    if not snapshot:
        recent = lib.search(library, channel, kind="performance", episode=platform, limit=1)
        if not recent:
            return dict(status="no_history", platform=platform, matches=[], leaders=[])
        snapshot = recent[0]["id"]
    source = lib.entry(library, channel, snapshot)
    if source["kind"] != "performance" or source["episode"] != platform:
        raise ValueError("Select a performance snapshot from this channel and platform")
    rows = [r for r in json.loads(source["text"]) if r[metric] is not None]
    baseline = median(r[metric] for r in rows) if rows else None
    status = "small_sample" if len(rows) < 3 else ("zero_median" if not baseline else "measured")
    proposed_words = lib.tokens(proposed)
    for row in rows:
        words = lib.tokens(row["hook"])
        union = words | proposed_words
        row.update(topicOverlap=lib.relevance(topic, row["topic"], row["hook"], [row["archetype"]]),
                   hookOverlap=round(len(words & proposed_words)/len(union), 3) if proposed_words and union else None,
                   relativeToMedian=round(row[metric]/baseline, 3) if baseline else None)
    matched = [r for r in rows if r["topicOverlap"] or r["hookOverlap"]]
    matched.sort(key=lambda r: (r["topicOverlap"], r["hookOverlap"] or 0, r[metric]), reverse=True)
    leaders = sorted((r for r in rows if status == "measured" and r[metric] > baseline),
                     key=lambda r: r[metric], reverse=True)
    return dict(status=status, platform=platform, snapshot=snapshot, cohort=source["title"],
                metric=metric, posts=len(rows), median=baseline, matches=matched[:limit], leaders=leaders[:limit],
                caution="Historical data only. Word overlap and past performance cannot establish causation.")


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--channel", required=True)
    common.add_argument("--platform", required=True, choices=PLATFORMS)
    common.add_argument("--library", type=Path, default=Path("marketing/library"))
    save = actions.add_parser("import", parents=[common])
    save.add_argument("csv", type=Path)
    save.add_argument("--window", required=True, help="Name the period and exposure interval")
    query = actions.add_parser("compare", parents=[common])
    query.add_argument("--topic", required=True)
    query.add_argument("--proposed", default="")
    query.add_argument("--metric", choices=["views", "retention3"], default="views")
    query.add_argument("--snapshot")
    query.add_argument("--limit", type=int, default=5)
    opts = parser.parse_args(argv)
    if opts.action == "import":
        return remember(opts.library, opts.channel, opts.platform, opts.csv, opts.window)
    return compare(opts.library, opts.channel, opts.platform, opts.topic, proposed=opts.proposed,
                   metric=opts.metric, snapshot=opts.snapshot, limit=opts.limit)


if __name__ == "__main__":
    try:
        print(lib.encode(cli()))
    except (csv.Error, OSError, sqlite3.Error, TypeError, ValueError, KeyError) as error:
        sys.exit(f"Performance error: {error}")
