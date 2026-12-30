"""Compare each account's strongest posts to its own median and typical post."""
from collections import Counter, defaultdict
from fractions import Fraction
import re

from rank_outliers import normalize, post_keys


def _samples(rows, metric, *, include_empty=False):
    """Deduplicate within each metric so missing counts cannot hide a valid row."""
    groups, seen, dropped = defaultdict(list), set(), Counter()
    for index, row in enumerate(rows, 1):
        post = normalize(row, index) if isinstance(row, dict) else None
        if not post or not re.fullmatch(r"[\w.-]{1,64}", post["ownerUsername"]):
            dropped["missing or invalid handle"] += 1
            continue
        owner = post["ownerUsername"]
        if include_empty:
            groups.setdefault(owner, [])
        if post[metric] is None:
            dropped["missing or invalid metric"] += 1
            continue
        keys = post_keys(post, row)
        duplicate = not seen.isdisjoint(keys)
        seen.update(keys)
        if duplicate:
            dropped["duplicate"] += 1
            continue
        # Keep post values scalar so mutating a copy cannot change another pair.
        for field in ("caption", "timestamp"):
            if not isinstance(post[field], str):
                post[field] = None
        groups[owner].append(post)
    return groups, dropped


def _baseline(posts, metric):
    """Sort a nonempty sample and return its median and first typical index."""
    posts.sort(key=lambda p: -p[metric])
    # The lower middle observation is nearest the median without exceeding
    # it. The first occurrence also partitions off all strictly higher posts.
    lower = posts[len(posts) // 2][metric]
    upper = posts[(len(posts) - 1) // 2][metric]
    median = Fraction(lower + upper, 2)
    typical = next(i for i, p in enumerate(posts) if p[metric] == lower)
    return median, typical


def _number(median):
    """Keep exact medians for ranking and serialize as ordinary JSON numbers."""
    return int(median) if median.denominator == 1 else float(median)


def breakdown(rows, min_posts):
    """Report both metrics for every valid handle, including ineligible accounts.

    Row numbers refer to the original export. A flat sample can have the same
    best and typical row. A zero median has no ratio, and a missing sample has
    no observations or median.
    """
    if type(min_posts) is not int or min_posts < 1:
        raise ValueError("Use a positive integer threshold")

    accounts = {}
    for metric in ("views", "engagement"):
        groups, _ = _samples(rows, metric, include_empty=True)
        for owner, posts in groups.items():
            account = accounts.setdefault(owner, {"ownerUsername": owner})
            summary = dict(count=len(posts), low_confidence=len(posts) < min_posts,
                           median=None, best=None, best_row=None, typical=None, typical_row=None, ratio=None)
            if posts:
                median, index = _baseline(posts, metric)
                best, typical = posts[0], posts[index]
                summary.update(median=_number(median), best=best[metric], best_row=best["row"],
                               typical=typical[metric], typical_row=typical["row"],
                               ratio=float(best[metric] / median) if median else None)
            account[metric] = summary
    return list(accounts.values())


def pairs(rows, metric, top, min_posts, winners_per_account=1):
    """Select up to top accounts by best unrounded multiple of their median.

    Return winners grouped by account in descending metric order. Each pair
    has a fresh copy of the account's control for independent media annotation.
    """
    if metric not in ("engagement", "views", "likesCount"):
        raise ValueError("Choose engagement, views or likesCount")
    if any(type(n) is not int or n < 1 for n in (top, min_posts, winners_per_account)):
        raise ValueError("Use positive integer limits")

    groups, dropped = _samples(rows, metric)
    candidates = []
    for posts in groups.values():
        median, index = _baseline(posts, metric)
        if not median:
            dropped["zero account median"] += len(posts)
        elif index == 0:
            dropped["no above-median post"] += len(posts)
        else:
            candidates.append((posts[0][metric] / median, posts, median, index))

    candidates.sort(key=lambda item: item[0], reverse=True)
    picks = []
    for _, posts, median, index in candidates[:top]:
        common = dict(metric=metric, handle_median=_number(median), handle_post_count=len(posts),
                      low_confidence=len(posts) < min_posts)
        typical = dict(posts[index], rank=index + 1, breakout=float(posts[index][metric] / median), **common)
        for rank, post in enumerate(posts[:min(index, winners_per_account)], 1):
            winner = dict(post, rank=rank, breakout=float(post[metric] / median), **common)
            picks.append((winner, typical.copy()))

    return picks, dict(rows=len(rows), scored=len(rows) - sum(dropped.values()),
                       accounts=len(groups), eligible_accounts=len(candidates), pairs=len(picks),
                       low_confidence_pairs=sum(p["low_confidence"] for p, _ in picks),
                       exclusions=dict(dropped))
