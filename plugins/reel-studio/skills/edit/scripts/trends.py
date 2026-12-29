"""Build a local Reel watchlist from authorized metadata and recommend fresh examples."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import datetime, timezone
from html import escape
import json
import math
from pathlib import Path
import re
import sqlite3
from statistics import median
import subprocess
import sys

from rank_outliers import normalize

DB = Path("marketing/research/trends.sqlite3")
HANDLE = r"[a-z0-9._]{1,30}"
CODE = r"[A-Za-z0-9_-]{1,64}"
LINK = re.compile(r"https://(?:www\.)?instagram\.com/(reels?|p)/(" + CODE + r")/?")
DAY = 86400


def database(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("Choose a local database file")
    if not path.exists():
        path.touch(mode=0o600, exist_ok=False)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS snapshots(
            shortcode TEXT, observed REAL, handle TEXT, published REAL, caption TEXT,
            views INTEGER, likes INTEGER, engagement INTEGER, PRIMARY KEY(shortcode, observed));
        CREATE TABLE IF NOT EXISTS interests(term TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS ratings(shortcode TEXT PRIMARY KEY, vote INTEGER);
    """)
    return db


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def seconds(value):
    # Python 3.9 expects a colon in the UTC offset. Meta can return +0000.
    stamp = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", str(value).strip().replace("Z", "+00:00"))
    stamp = re.sub(r"\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), stamp)
    dt = datetime.fromisoformat(stamp)
    return dt.replace(tzinfo=dt.tzinfo or timezone.utc).timestamp()


def read_export(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        data = list(csv.DictReader(stream)) if path.suffix.lower() == ".csv" else json.load(stream)
    observed = path.stat().st_mtime
    if isinstance(data, dict):
        if data.get("fetched_utc"):
            observed = seconds(data["fetched_utc"])
        data = data.get("items", data.get("posts"))
    if not isinstance(data, list):
        raise ValueError("Use CSV, a JSON array or a JSON object with items or posts")
    return data, observed


def snapshot(row, observed):
    if not isinstance(row, dict):
        raise ValueError("invalid row")
    # Insights can return an integer count as an integral JSON float.
    clean = {k: int(v) if type(v) is float and v.is_integer() else v for k, v in row.items()}
    for key, alias in (("url", "permalink"), ("type", "media_product_type"),
                       ("likes", "like_count"), ("comments", "comments_count"),
                       ("views", "video_view_count")):
        if alias in clean:
            clean.setdefault(key, clean[alias])
    post = normalize(clean, 0)
    if not post or not re.fullmatch(HANDLE, post["ownerUsername"]):
        raise ValueError("invalid handle")
    link = LINK.fullmatch(post["url"])
    code = row.get("shortCode") or row.get("shortcode") or (link and link[2])
    if not isinstance(code, str) or not re.fullmatch(CODE, code):
        raise ValueError("missing or invalid shortcode")
    if post["url"] and (not link or link[2] != code):
        raise ValueError("invalid or conflicting Instagram URL")
    if post["type"] not in ("reel", "reels") and not (
            post["type"] == "unknown" and link and link[1] != "p"):
        raise ValueError("not a Reel or video")
    try:
        published = seconds(post["timestamp"])
    except (ValueError, OverflowError, OSError):
        raise ValueError("invalid publication time") from None
    if published > observed:
        raise ValueError("published after observation")
    counts = [post[key] for key in ("views", "likesCount", "engagement")]
    if all(value is None for value in counts) or any((value or 0) >= 2**63 for value in counts):
        raise ValueError("invalid or unavailable metrics")
    caption = post["caption"] if isinstance(post["caption"], str) else ""
    return (code, observed, post["ownerUsername"], published, caption, *counts)


def ingest(db, paths, observed=None):
    skipped, added = Counter(), 0
    for path in paths:
        rows, fetched = read_export(path)
        for row in rows:
            try:
                values = snapshot(row, fetched if observed is None else observed)
            except ValueError as error:
                skipped[str(error)] += 1
                continue
            if db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?,?,?,?,?,?)", values).rowcount:
                added += 1
            else:
                skipped["duplicate snapshot"] += 1
    total = db.execute("SELECT COUNT(DISTINCT shortcode) FROM snapshots").fetchone()[0]
    return dict(added_snapshots=added, skipped=dict(skipped), reels=total)


def history(db, code):
    rows = db.execute('''SELECT observed, views, likes, engagement FROM snapshots
                         WHERE shortcode=? ORDER BY observed''', (code,))
    snapshots = [dict(observed_utc=utc(t), views=v, likes=l, engagement=e) for t, v, l, e in rows]
    if not snapshots:
        raise ValueError("Unknown Reel shortcode")
    return dict(shortcode=code, snapshots=snapshots)


def profile(db, terms):
    terms = sorted({term.casefold().lstrip("#") for term in terms})
    if any(not re.fullmatch(r"\w{1,64}|@" + HANDLE, term) for term in terms):
        raise ValueError("Use separate keywords, hashtags or @handles")
    db.execute("DELETE FROM interests")
    db.executemany("INSERT INTO interests VALUES (?)", [(key,) for key in terms])
    return {"interests": terms}


def feedback(db, code, action):
    if not db.execute("SELECT 1 FROM snapshots WHERE shortcode=?", (code,)).fetchone():
        raise ValueError("Unknown Reel shortcode")
    db.execute("DELETE FROM ratings WHERE shortcode=?", (code,))
    if action != "clear":
        db.execute("INSERT INTO ratings VALUES (?,?)", (code, 1 if action == "like" else -1))
    return dict(shortcode=code, feedback=action)


def library(db, now):
    # The latest counts may come from Insights, which does not provide a caption.
    rows = db.execute("""
        SELECT s.*, r.vote, (SELECT caption FROM snapshots c
            WHERE c.shortcode=s.shortcode AND c.observed<=s.observed AND c.caption!=''
            ORDER BY observed DESC LIMIT 1) AS text
        FROM snapshots s LEFT JOIN ratings r USING(shortcode)
        WHERE s.observed=(SELECT MAX(observed) FROM snapshots m
            WHERE m.shortcode=s.shortcode AND m.observed<=?)
        ORDER BY s.published, s.shortcode""", (now,))
    for row in rows:
        post = dict(row)
        post["caption"] = post.pop("text") or ""
        post["topics"] = sorted(set(re.findall(r"#(\w+)", post["caption"].casefold())))
        post["features"] = set(post["topics"]) | {"@" + post["handle"]}
        yield post


def recommend(db, now, metric="views", days=30, top=12, per_handle=2):
    if not 1 <= top <= 100 or min(days, per_handle) < 1:
        raise ValueError("Choose positive limits and at most 100 results")
    terms = {row[0] for row in db.execute("SELECT term FROM interests")}
    posts = list(library(db, now))
    weights, baselines = Counter(), defaultdict(list)
    for post in posts:
        if post["vote"]:
            for key in post["features"]:
                weights[key] += post["vote"]
        if post[metric] is not None:
            baselines[post["handle"]].append((post["published"], post[metric]))

    candidates = []
    for post in posts:
        owner, value = post["handle"], post[metric]
        age = (now - post["published"]) / DAY
        if age > days or post["vote"] or not value:
            continue
        prior = baselines[owner]
        end = bisect_left(prior, (post["published"],))
        start = max(end - 30, bisect_left(prior, (post["published"] - 90 * DAY,)))
        sample = [count for _, count in prior[start:end]]
        baseline = median(sample) if sample else None
        ratio = value / baseline if baseline else None
        weak = len(sample) < 3 or ratio is None
        matches = terms & (post["features"] | set(re.findall(r"\w+", post["caption"].casefold())))
        affinity = sum(weights[key] for key in post["features"])
        # Limit the influence of tiny baselines, repeated votes and hashtag stuffing.
        lift = 1 if weak else min(5, max(.25, ratio)) ** .75
        personal = .8 * min(2, len(matches)) + .4 * max(-3, min(3, affinity))
        score = (1 + math.log1p(value) / 8) * lift * 2 ** (personal - age / 14)
        reasons = [f"{age:.1f} days old", f"{value:,} {metric}"]
        if ratio is not None:
            reasons.append(f"{ratio:.2f}× median of {len(sample)} earlier Reels")
        if weak:
            reasons.append("Limited baseline, relative lift omitted")
        if matches:
            reasons.append("Matches " + ", ".join(sorted(matches)))
        if affinity:
            reasons.append("Similar to liked Reels" if affinity > 0 else "Similar to hidden Reels")
        code = post["shortcode"]
        candidates.append(dict(shortcode=code, handle=owner, caption=post["caption"],
                               topics=post["topics"], url=f"https://www.instagram.com/reel/{code}/",
                               timestamp=utc(post["published"]), observed_utc=utc(post["observed"]),
                               metric=metric, value=value, score=round(score, 6), reasons=reasons,
                               baseline_count=len(sample), handle_median=baseline, low_confidence=weak,
                               breakout=round(ratio, 3) if ratio is not None else None))

    used, picks = Counter(), []
    for item in sorted(candidates, key=lambda x: (-x["score"], -x["value"], x["shortcode"])):
        if used[item["handle"]] < per_handle:
            used[item["handle"]] += 1
            picks.append(dict(item, rank=len(picks) + 1))
            if len(picks) == top:
                break
    return dict(generated_utc=utc(now), metric=metric, days=days, reels=len(posts),
                interests=sorted(terms), candidates=len(candidates), recommendations=picks)


def html_report(report):
    body = ['<!doctype html><html lang="en"><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<title>Reel watchlist</title><style>body{margin:3em auto;max-width:48rem;padding:0 1em;'
            'font:17px/1.5 system-ui;color:#17233c;background:#f4f6fb;overflow-wrap:anywhere}'
            'article{margin:1em 0;padding:1.2em;background:white;border-radius:1em}'
            'small{color:#485674}a{color:#1752bf}</style><main><h1>Reel watchlist</h1>',
            f'<p>{report["reels"]} saved · {report["candidates"]} eligible · '
            f'{report["days"]} days · {report["metric"]}</p><small>{report["generated_utc"]}</small>']
    if not report["recommendations"]:
        body.append("<p>No matching Reels. Import recent data or change the metric or time window.</p>")
    for row in report["recommendations"]:
        body.append(f'<article><b>{row["rank"]}. <a rel="noreferrer" href="{escape(row["url"])}">'
                    f'@{escape(row["handle"])} · {escape(row["shortcode"])}</a></b>'
                    f'<p>{escape(row["caption"][:300])}</p><p>{escape(" · ".join(row["reasons"]))}</p>'
                    f'<small>Published {row["timestamp"][:10]} · Snapshot {row["observed_utc"][:10]}'
                    '</small></article>')
    return "\n".join(body) + "</main></html>"


def refresh(args):
    """Reuse the existing clients and retain their fresh-file and charge safeguards."""
    public = args.source == "apify"
    pattern = r"@?[A-Za-z0-9._]{1,30}" if public else r"[1-9][0-9]{0,31}"
    if not all(re.fullmatch(pattern, item) for item in args.targets):
        raise ValueError("Use public handles for Apify or published numeric media IDs for Insights")
    if any(n is not None and n <= 0 for n in (args.days, args.limit)):
        raise ValueError("Choose positive days and limit")
    if not public and (args.max_usd or args.days or args.limit):
        raise ValueError("Budget, days and limit apply only to Apify")
    if not args.execute and not public:
        return dict(preview=True, source=args.source, media_ids=args.targets)
    script = "ig_scrape.py" if public else "ig_insights.py"
    command = [sys.executable, "-B", str(Path(__file__).with_name(script)), *args.targets]
    if public:
        command += ["--days", str(args.days or 14), "--limit", str(args.limit or 30)]
        if args.execute:
            if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,4})?", args.max_usd or "") or float(args.max_usd) <= 0:
                raise ValueError("Apify execution requires an explicitly approved --max-usd")
            command += ["--execute", "--max-usd", args.max_usd]
    if args.execute:
        if not args.save or args.save.suffix.lower() != ".json":
            raise ValueError("Use --save with a fresh .json path for the export")
        if args.save.is_symlink() or args.save.exists():
            raise ValueError("Choose a fresh snapshot path")
        command += ["--out", str(args.save.absolute())]
    subprocess.run(command, check=True, stdout=sys.stderr)
    return dict(preview=not args.execute, source=args.source)


def write_new(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(content + "\n")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--db", type=Path, default=DB)
    actions = cli.add_subparsers(dest="action", required=True)
    load = actions.add_parser("ingest")
    load.add_argument("paths", nargs="+", type=Path)
    load.add_argument("--observed", type=seconds, help="Override observation time with ISO 8601")
    actions.add_parser("history").add_argument("shortcode")
    actions.add_parser("prefer").add_argument("terms", nargs="*", help="Replace interests or clear with none")
    vote = actions.add_parser("feedback")
    vote.add_argument("shortcode")
    vote.add_argument("vote", choices=("like", "hide", "clear"))
    rank = actions.add_parser("recommend")
    rank.add_argument("--metric", choices=("views", "likes", "engagement"), default="views")
    rank.add_argument("--days", type=int, default=30)
    rank.add_argument("--top", type=int, default=12)
    rank.add_argument("--per-handle", type=int, default=2)
    rank.add_argument("--out", type=Path)
    rank.add_argument("--html", type=Path)
    fetch = actions.add_parser("refresh", allow_abbrev=False)
    fetch.add_argument("source", choices=("apify", "insights"))
    fetch.add_argument("targets", nargs="+")
    fetch.add_argument("--execute", action="store_true")
    fetch.add_argument("--max-usd")
    fetch.add_argument("--limit", type=int)
    fetch.add_argument("--days", type=int)
    fetch.add_argument("--save", type=Path)
    args = cli.parse_args(argv)
    try:
        if args.action == "refresh" and not args.execute:
            print(json.dumps(refresh(args)))
            return
        with closing(database(args.db)) as db, db:
            if args.action == "ingest":
                result = ingest(db, args.paths, args.observed)
            elif args.action == "refresh":
                refresh(args)
                result = ingest(db, [args.save])
            elif args.action == "history":
                result = history(db, args.shortcode)
            elif args.action == "prefer":
                result = profile(db, args.terms)
            elif args.action == "feedback":
                result = feedback(db, args.shortcode, args.vote)
            else:
                paths = [p for p in (args.html, args.out) if p]
                if (any(p.exists() or p.is_symlink() for p in paths)
                        or len({p.resolve() for p in paths}) < len(paths)):
                    raise ValueError("Choose distinct fresh output paths")
                result = recommend(db, datetime.now(timezone.utc).timestamp(), args.metric,
                                   args.days, args.top, args.per_handle)
                if args.html:
                    write_new(args.html, html_report(result))
        output = json.dumps(result, indent=2, ensure_ascii=False)
        if args.action == "recommend" and args.out:
            write_new(args.out, output)
        else:
            print(output)
    except subprocess.CalledProcessError:
        cli.error("Refresh failed. Check the original run and export before retrying.")
    except (OSError, sqlite3.Error, csv.Error, ValueError, OverflowError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
