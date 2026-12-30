"""Pair each account's strongest post with a typical post from the same export."""
from collections import Counter, defaultdict
import re

from rank_outliers import normalize


def pairs(rows, metric, top, min_posts):
    """Return one pair per qualifying account and row-level exclusion counts.

    Rank is within the account. Keep the unrounded ratio for ordering across
    accounts. A small sample is flagged on both posts, never silently dropped.
    """
    if metric not in ("engagement", "views", "likesCount"):
        raise ValueError("Choose engagement, views or likesCount")
    if any(type(n) is not int or n < 1 for n in (top, min_posts)):
        raise ValueError("Use positive integer limits")

    groups, seen, dropped = defaultdict(list), set(), Counter()
    for index, row in enumerate(rows, 1):
        post = normalize(row, index) if isinstance(row, dict) else None
        if not post or not re.fullmatch(r"[\w.-]{1,64}", post["ownerUsername"]):
            dropped["missing or invalid handle"] += 1
            continue
        if post[metric] is None:
            dropped["missing or invalid metric"] += 1
            continue
        owner = post["ownerUsername"]
        keys = {(owner, field, str(value).strip()) for field, value in (
            ("url", post["url"].rstrip("/")), ("id", row.get("id")),
            ("code", row.get("shortCode") or row.get("shortcode")))
            if type(value) in (str, int) and str(value).strip()}
        if seen.intersection(keys):
            dropped["duplicate"] += 1
            continue
        seen.update(keys)
        groups[owner].append(post)

    candidates = []
    for posts in groups.values():
        posts.sort(key=lambda p: -p[metric])
        # The lower middle observation is always nearest to the median and
        # never above it, even when multiple posts tie for first place.
        lower = posts[len(posts) // 2][metric]
        upper = posts[(len(posts) - 1) // 2][metric]
        if not upper:
            dropped["zero account median"] += len(posts)
            continue
        if posts[0][metric] == lower:
            dropped["no above-median post"] += len(posts)
            continue
        baseline = lower if lower == upper else (lower + upper) / 2
        rank, typical = next((i, p) for i, p in enumerate(posts, 1) if p[metric] == lower)
        for position, post in ((1, posts[0]), (rank, typical)):
            post.update(rank=position, metric=metric, handle_median=baseline,
                        handle_post_count=len(posts), low_confidence=len(posts) < min_posts,
                        breakout=post[metric] / baseline)
        candidates.append((posts[0], typical))

    candidates.sort(key=lambda pair: -pair[0]["breakout"])
    picks = candidates[:top]
    return picks, dict(rows=len(rows), scored=len(rows) - sum(dropped.values()),
                       accounts=len(groups), eligible_accounts=len(candidates), pairs=len(picks),
                       low_confidence_pairs=sum(p["low_confidence"] for p, _ in picks),
                       exclusions=dict(dropped))
