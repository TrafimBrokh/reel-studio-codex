"""Fetch lifetime Instagram Feed and Reels metrics for specified professional media."""
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from instagram import numeric, request

METRICS = ("views", "reach", "likes", "comments", "saved", "shares", "total_interactions")


def lifetime(item):
    """Preserve zero and unknown values. Never sum time buckets or assume missing means zero."""
    if item.get("period", "lifetime") != "lifetime":
        return None
    total = item.get("total_value")
    values = item.get("values")
    if not isinstance(total, dict) and isinstance(values, list) and len(values) == 1:
        total = values[0]
    value = total.get("value") if isinstance(total, dict) else None
    if type(value) in (float, int) and 0 <= value < 1e20 and math.isfinite(value):
        return value
    return None


def read_post(media_id):
    media_id = numeric(media_id)
    meta = request(media_id + "?fields=id,media_product_type,username,permalink,timestamp", user=True)
    product = meta.get("media_product_type")
    if meta.get("id") != media_id or product not in ("REELS", "FEED"):
        raise ValueError(f"Expected a Feed post or Reel for media ID {media_id}")
    names = METRICS + (("ig_reels_avg_watch_time",) if product == "REELS" else ())
    rows = request(media_id + "/insights?period=lifetime&metric=" + ",".join(names), user=True).get("data")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Unexpected Instagram insights response for {media_id}")
    post = {"id": media_id, "type": product.lower(), "handle": meta.get("username"),
            "timestamp": meta.get("timestamp"), "url": meta.get("permalink")}
    post.update(dict.fromkeys(names))
    for item in rows:
        key = item.get("name")
        if key in names:
            post[key] = lifetime(item)
    reach, actions = post["reach"], post["total_interactions"]
    post["interactions_per_100_reached"] = (
        round(actions * 100 / reach, 2) if reach and actions is not None else None)
    post["missing_metrics"] = [name for name in names if post[name] is None]
    return post


def report(media_ids):
    ids = list(dict.fromkeys(numeric(value) for value in media_ids))
    if not 1 <= len(ids) <= 25:
        raise ValueError("Choose 1–25 distinct media IDs")
    posts = [read_post(value) for value in ids]
    return {"fetched_utc": datetime.now(timezone.utc).isoformat(),
            "period": "lifetime", "posts": posts}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("media_ids", nargs="+", help="Published Instagram media IDs")
    cli.add_argument("-o", "--out", type=Path, help="New JSON report file, default stdout")
    args = cli.parse_args(argv)
    try:
        if args.out and (args.out.exists() or args.out.is_symlink()):
            raise ValueError("Choose a fresh report file")
        data = json.dumps(report(args.media_ids), indent=2, ensure_ascii=False)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf-8") as file:
                file.write(data + "\n")
            print(args.out)
        else:
            print(data)
    except (OSError, ValueError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
