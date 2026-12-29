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
import trend_sources as sources

DB = Path("marketing/research/trends.sqlite3")
HANDLE = r"[a-z0-9._]{1,30}"
CODE = r"[A-Za-z0-9_-]{1,64}"
LINK = re.compile(r"https://(?:www\.)?instagram\.com/(reels?|p)/(" + CODE + r")/?")
TIKTOK = re.compile(r"https://(?:www\.)?tiktok\.com/@([A-Za-z0-9._]{1,30})/video/([1-9][0-9]{0,20})/?")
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
    return export_rows(data, path.stat().st_mtime)


def export_rows(data, observed):
    if isinstance(data, dict):
        stamp = data.get("fetched_utc") or data.get("fetchedAt")
        if stamp:
            observed = seconds(stamp)
        if isinstance(data.get("data"), dict) and "videos" in data["data"]:
            data = data["data"]
        data = data.get("items", data.get("posts", data.get("videos", data.get("data"))))
    if not isinstance(data, list):
        raise ValueError("Use CSV, a JSON array or a JSON object with items, posts, videos or data")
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
    if "share_url" in clean:
        clean.setdefault("url", clean["share_url"])
    url = str(clean.get("url") or "").split("?")[0].split("#")[0].strip()
    platform = str(row.get("platform") or "").lower()
    if platform not in ("", "ig", "instagram", "tiktok"):
        raise ValueError("unsupported platform")
    clip = TIKTOK.fullmatch(url)
    tiktok = platform == "tiktok" or (not platform and (clip or "create_time" in row or "videoId" in row))
    if tiktok:
        if url and not clip:
            raise ValueError("invalid TikTok URL")
        ident = str(row.get("id") or row.get("video_id") or row.get("videoId") or (clip and clip[2]) or "")
        if not re.fullmatch("[1-9][0-9]{0,20}", ident) or (clip and ident != clip[2]):
            raise ValueError("invalid or conflicting TikTok ID")
        code = "tiktok:" + ident
        if clip and not (clean.get("username") or clean.get("handle")):
            clean["handle"] = clip[1]
        clean.setdefault("views", clean.get("view_count"))
        clean.setdefault("comments", clean.get("comment_count"))
        clean.setdefault("caption", clean.get("video_description") or clean.get("title"))
        if "timestamp" not in clean and re.fullmatch("[0-9]{1,11}", str(row.get("create_time"))):
            clean["timestamp"] = utc(int(row["create_time"]))
    post = normalize(clean, 0)
    if not post or not re.fullmatch(HANDLE, post["ownerUsername"]):
        raise ValueError("invalid handle")
    if tiktok:
        if clip and clip[1].lower() != post["ownerUsername"]:
            raise ValueError("conflicting TikTok handle")
        if post["type"] not in ("reel", "reels", "unknown", "tiktok"):
            raise ValueError("not a video")
    else:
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
    return ingest_batches(db, (read_export(path) for path in paths), observed)


def ingest_batches(db, batches, observed=None):
    skipped, added = Counter(), 0
    for rows, fetched in batches:
        stamp = fetched if observed is None else observed
        for row in rows:
            # tiktok_stats exports only counters. Reuse an earlier verified identity.
            if (isinstance(row, dict) and "videoId" in row and not row.get("timestamp")
                    and not row.get("create_time") and not row.get("id") and not row.get("video_id")):
                prior = db.execute("SELECT handle, published FROM snapshots WHERE shortcode=? AND observed<=? "
                                   "ORDER BY observed DESC LIMIT 1", ("tiktok:" + str(row["videoId"]), stamp)).fetchone()
                if prior:
                    row = dict(row, timestamp=utc(prior[1]))
                    row.setdefault("handle", prior[0])
            try:
                values = snapshot(row, stamp)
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
        post["platform"] = "tiktok" if post["shortcode"].startswith("tiktok:") else "instagram"
        post["creator"] = (post["platform"], post["handle"])
        post["features"] = set(post["topics"]) | {post["creator"]}
        yield post


def recommend(db, now, metric="views", days=30, top=12, per_handle=2, keywords=None):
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
            baselines[post["creator"]].append((post["published"], post[metric]))

    candidates = []
    for post in posts:
        owner, value = post["handle"], post[metric]
        age = (now - post["published"]) / DAY
        if age > days or post["vote"] or not value:
            continue
        prior = baselines[post["creator"]]
        end = bisect_left(prior, (post["published"],))
        start = max(end - 30, bisect_left(prior, (post["published"] - 90 * DAY,)))
        sample = [count for _, count in prior[start:end]]
        baseline = median(sample) if sample else None
        ratio = value / baseline if baseline else None
        weak = len(sample) < 3 or ratio is None
        words = set(re.findall(r"\w+", post["caption"].casefold())) | {"@" + owner}
        if keywords and not (keywords & words):
            continue
        matches = terms & words
        affinity = sum(weights[key] for key in post["features"])
        # Limit the influence of tiny baselines, repeated votes and hashtag stuffing.
        lift = 1 if weak else min(5, max(.25, ratio)) ** .75
        personal = .8 * min(2, len(matches)) + .4 * max(-3, min(3, affinity))
        score = (1 + math.log1p(value) / 8) * lift * 2 ** (personal - age / 14)
        reasons = [f"{age:.1f} days old", f"{value:,} {metric}"]
        if ratio is not None:
            reasons.append(f"{ratio:.2f}× median of {len(sample)} earlier videos")
        if weak:
            reasons.append("Limited baseline, relative lift omitted")
        if matches:
            reasons.append("Matches " + ", ".join(sorted(matches)))
        if affinity:
            reasons.append("Similar to liked videos" if affinity > 0 else "Similar to hidden videos")
        code = post["shortcode"]
        tiktok = post["platform"] == "tiktok"
        ident = code.split(":")[-1]
        link = (f"https://www.tiktok.com/@{owner}/video/{ident}" if tiktok else
                f"https://www.instagram.com/reel/{code}/")
        candidates.append(dict(shortcode=code, handle=owner, caption=post["caption"],
                               platform=post["platform"], type="video" if tiktok else "reel", id=ident,
                               views=post["views"], likes=post["likes"], topics=post["topics"], url=link,
                               timestamp=utc(post["published"]), observed_utc=utc(post["observed"]),
                               metric=metric, value=value, score=round(score, 6), reasons=reasons,
                               baseline_count=len(sample), handle_median=baseline, low_confidence=weak,
                               breakout=round(ratio, 3) if ratio is not None else None))

    used, picks = Counter(), []
    for item in sorted(candidates, key=lambda x: (-x["score"], -x["value"], x["shortcode"])):
        creator = item["platform"], item["handle"]
        if used[creator] < per_handle:
            used[creator] += 1
            picks.append(dict(item, rank=len(picks) + 1))
            if len(picks) == top:
                break
    return dict(generated_utc=utc(now), metric=metric, days=days, reels=len(posts),
                interests=sorted(terms), candidates=len(candidates), recommendations=picks)


def feed(db, now, niche="all", lang="ru", top=12, metric="views", refresh=None, automatic=False):
    if (niche not in ("all", *sources.NICHES) or lang not in sources.LANGUAGES
            or metric not in ("views", "likes", "engagement") or not 1 <= top <= 100):
        raise ValueError("Выберите нишу, язык, показатель и размер ленты от 1 до 100")
    keywords = set(sources.NICHES[niche][1].split()) if niche != "all" else set()
    report = recommend(db, now, metric, top=top, keywords=keywords)
    interests = set(report["interests"])
    ideas = []
    for key, (label, tags, *prompts) in sources.NICHES.items():
        if niche in ("all", key):
            for title, prompt in prompts:
                ideas.append(dict(niche=key, label=label, title=title, prompt=prompt,
                                  matches=sorted(interests.intersection(tags.split()))))
    ideas.sort(key=lambda item: -len(item["matches"]))
    rows, updated, warning = sources.topics(db, now, lang, refresh == "wiki", automatic)
    public = []
    for row in rows:
        words = set(re.findall(r"\w+", row["title"].casefold()))
        if not keywords or words & keywords:
            public.append(dict(row, matches=sorted(words & interests)))
    public.sort(key=lambda item: -len(item["matches"]))
    return dict(report, niche=niche, niches={key: row[0] for key, row in sources.NICHES.items()},
                ideas=ideas[:top], public=public[:top], language=lang,
                wiki_updated=utc(updated) if updated is not None else None, warning=warning)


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
        body.append("<p>No matching videos. Import recent data or change the metric or time window.</p>")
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
    stream = actions.add_parser("feed", allow_abbrev=False)
    stream.add_argument("--niche", choices=("all", *sources.NICHES), default="all")
    stream.add_argument("--lang", choices=sources.LANGUAGES, default="ru")
    stream.add_argument("--top", type=int, default=12)
    stream.add_argument("--metric", choices=("views", "likes", "engagement"), default="views")
    stream.add_argument("--out", type=Path)
    online = stream.add_mutually_exclusive_group()
    online.add_argument("--refresh", choices=("wiki", "dataset"))
    online.add_argument("--auto", action="store_true", help="Update Wikimedia on access after six hours")
    chart = actions.add_parser("youtube", allow_abbrev=False)
    chart.add_argument("--region", default="US")
    chart.add_argument("--category", default="0")
    chart.add_argument("--top", type=int, choices=range(1, 51), default=12)
    chart.add_argument("--execute", action="store_true")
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
        if args.action == "youtube":
            data = dict(source="YouTube", region=args.region, category=args.category, preview=not args.execute)
            if args.execute:
                data["videos"] = sources.youtube(args.region, args.category, args.top)
            print(json.dumps(data, ensure_ascii=False))
            return
        if args.action == "refresh" and not args.execute:
            print(json.dumps(refresh(args)))
            return
        with closing(database(args.db)) as db, db:
            if args.action == "feed":
                if args.out and (args.out.is_symlink() or args.out.exists()):
                    raise ValueError("Choose a fresh output path")
                if not 1 <= args.top <= 100:
                    raise ValueError("Choose 1–100 results")
                now = datetime.now(timezone.utc).timestamp()
                loaded = None
                if args.refresh == "dataset":
                    loaded = ingest_batches(db, [export_rows(sources.dataset(), now)])
                result = feed(db, now, args.niche, args.lang, args.top, args.metric, args.refresh, args.auto)
                if loaded is not None:
                    result["imported"] = loaded
            elif args.action == "ingest":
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
        if args.action in ("feed", "recommend") and args.out:
            write_new(args.out, output)
        else:
            print(output)
    except subprocess.CalledProcessError:
        cli.error("Refresh failed. Check the original run and export before retrying.")
    except (OSError, sqlite3.Error, csv.Error, ValueError, OverflowError, RecursionError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
