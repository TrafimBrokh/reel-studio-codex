"""Find repeated features in above-median posts and draft three evidence-linked filming tests."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import re
from statistics import median
from urllib.parse import urlencode

from ig_insights import lifetime
from instagram import numeric, request
from rank_outliers import count


METRICS = ("views", "reach", "likes", "engagement", "saved", "shares")
IG_LINK = re.compile(r"https://(?:www\.)?instagram\.com/(reels?|p)/([A-Za-z0-9_-]{1,64})/?")
GENERIC = {"reels", "instagram", "tiktok", "viral", "fyp", "explore", "trending", "рекомендации"}


def handle(value):
    clean = value.strip().lower().removeprefix("@") if isinstance(value, str) else ""
    if not re.fullmatch(r"[a-z0-9._]{1,30}", clean):
        raise ValueError("Expected an account handle")
    return clean


def author(row):
    return row.get("username") or row.get("ownerUsername") or row.get("handle")


def fetch(owner, account, limit, metric):
    """Match only the authorized account. Ignore all API-supplied paging URLs."""
    fields = "id,username,followers_count"
    if account:
        profile = request(numeric(account) + "?fields=" + fields, user=True)
        if profile.get("id") != account or handle(profile.get("username")) != owner:
            raise ValueError("Instagram account does not match the requested handle")
    else:
        query = urlencode({"fields": "instagram_business_account{" + fields + "}", "limit": 100})
        pages = request("me/accounts?" + query, user=True).get("data")
        if not isinstance(pages, list):
            raise ValueError("Invalid Instagram account list")
        linked = [p.get("instagram_business_account") for p in pages if isinstance(p, dict)]
        matches = [p for p in linked if isinstance(p, dict) and str(p.get("username")).lower() == owner]
        if len(matches) != 1:
            raise ValueError("No unique linked account in first 100 Pages. Use --account with an authorized IG ID")
        profile = matches[0]
    account = numeric(profile.get("id"))
    fields = "id,username,media_product_type,media_type,permalink,caption,timestamp,like_count,comments_count"
    media = request(account + "/media?fields=" + fields + "&limit=" + str(limit), user=True).get("data")
    if not isinstance(media, list):
        raise ValueError("Invalid Instagram media list")
    posts = []
    for item in media[:limit]:
        if not isinstance(item, dict) or item.get("media_product_type") not in ("REELS", "FEED"):
            continue
        if handle(item.get("username")) != owner:
            continue
        post = dict(item, followers=profile.get("followers_count"))
        if metric not in ("likes", "engagement"):
            path = numeric(item.get("id")) + "/insights?period=lifetime&metric=" + metric
            data = request(path, user=True).get("data")
            if not isinstance(data, list):
                raise ValueError("Invalid Instagram insights")
            post[metric] = next((lifetime(x) for x in data if isinstance(x, dict)
                                 and x.get("name") == metric), None)
        posts.append(post)
    return posts


def load(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        data = list(csv.DictReader(stream)) if path.suffix.lower() == ".csv" else json.load(stream)
    defaults = {}
    if isinstance(data, dict):
        defaults = {k: data[k] for k in ("handle", "platform", "followers") if k in data}
        if isinstance(data.get("data"), dict):
            data = data["data"]
        data = next((data[k] for k in ("posts", "items", "videos", "recommendations", "data")
                     if isinstance(data.get(k), list)), None)
    if not isinstance(data, list):
        raise ValueError("Supply CSV, a JSON array, or an export with posts, items, videos or recommendations")
    return [{**defaults, **r} for r in data if isinstance(r, dict)]


def counter(value):
    if type(value) is float and value.is_integer():
        value = int(value)
    return count(value)


def identity(row, owner, platform):
    raw = str(row.get("url") or row.get("permalink") or row.get("share_url") or "")
    url = re.split("[?#]", raw.strip())[0]
    key = str(row.get("id") or row.get("videoId") or "")
    if key and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
        raise ValueError("invalid post identity")
    if platform == "tiktok":
        link = re.fullmatch(r"https://(?:www\.)?tiktok\.com/@([\w.]+)/video/(\d{1,20})/?", url)
        if url and (not link or link[1].lower() != owner or key and key != link[2]):
            raise ValueError("conflicting TikTok URL")
        key = key or (link and link[2])
        if not key or not re.fullmatch("[0-9]{1,20}", key):
            raise ValueError("missing TikTok ID")
        return key, f"https://www.tiktok.com/@{owner}/video/{key}", "video"
    link = IG_LINK.fullmatch(url)
    code = row.get("shortCode") or row.get("shortcode")
    if url and (not link or code and code != link[2]):
        raise ValueError("invalid or conflicting Instagram URL")
    kind = str(row.get("media_product_type") or row.get("type") or "").lower()
    if kind == "story":
        raise ValueError("story")
    reel = kind in ("reel", "reels") or bool(link and link[1].startswith("reel"))
    kind = "reel" if reel else str(row.get("media_type") or kind or "post").lower()
    code = code or (link and link[2])
    if code and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(code)):
        url = f"https://www.instagram.com/{'reel' if reel else 'p'}/{code}/"
        return key or code, url, kind
    if not key:
        raise ValueError("missing post identity")
    return key, None, kind


def normalize(row, platform, metric):
    raw_url = str(row.get("url") or row.get("share_url") or "")
    inferred = "tiktok" if "tiktok.com/" in raw_url or "create_time" in row else "instagram"
    if str(row.get("platform") or inferred).lower() != platform:
        raise ValueError("other platform")
    owner = handle(author(row))
    key, url, kind = identity(row, owner, platform)
    caption = row.get("caption") or row.get("video_description") or row.get("title") or ""
    caption = " ".join(caption.split())[:2200] if isinstance(caption, str) else ""
    tags = row.get("topics") or row.get("tags") or []
    if isinstance(tags, str):
        tags = re.split(r"[,\s]+", tags)
    labels = re.findall(r"#(\w+)", caption)
    if isinstance(tags, list):
        labels.extend(tag.lstrip("#") for tag in tags if isinstance(tag, str))
    topics = list(dict.fromkeys(t.casefold() for t in labels if re.fullmatch(r"\w{2,48}", t)
                                and t.casefold() not in GENERIC))[:15]
    likes = counter(row.get("likes", row.get("like_count", row.get("likesCount"))))
    comments = counter(row.get("comments", row.get("comments_count",
                       row.get("commentsCount", row.get("comment_count")))))
    views = counter(row.get("views", row.get("view_count", row.get("videoViewCount"))))
    engagement = likes + comments if None not in (likes, comments) else None
    values = dict(views=views, likes=likes, comments=comments, engagement=engagement,
                  reach=counter(row.get("reach")), saved=counter(row.get("saved")),
                  shares=counter(row.get("shares", row.get("share_count"))))
    if values[metric] is None and row.get("metric") == metric:
        values[metric] = counter(row.get("value"))
    if values[metric] is None:
        raise ValueError("unknown metric")
    return dict(id=key, handle=owner, platform=platform, url=url, type=kind, caption=caption,
                topics=topics, timestamp=row.get("timestamp") or row.get("create_time"),
                followers=counter(row.get("followers", row.get("followers_count"))),
                metric=metric, value=values[metric], **values)


def features(post):
    yield "format", post["type"]
    for topic in post["topics"]:
        yield "topic", topic
    text = post["caption"]
    if text:
        yield "caption", "up to 12 words" if len(text.split()) <= 12 else "over 12 words"
        if "?" in re.split(r"[.!]", text[:120])[0]:
            yield "opening", "question"
        if re.match(r"^\d+\b", text):
            yield "opening", "number"


def example(post):
    return {k: post[k] for k in ("id", "url", "handle", "metric", "value", "type", "timestamp", "topics")}


def patterns(posts, wins):
    counts = Counter(f for post in posts for f in features(post))
    matches = defaultdict(list)
    for post in wins:
        for f in features(post):
            matches[f].append(post)
    result = []
    for (group, label), rows in matches.items():
        if len(rows) < 2:
            continue
        result.append(dict(feature=group, label=label, above_median=len(rows), total=counts[group, label],
                           examples=[example(p) for p in rows[:2]]))
    return sorted(result, key=lambda x: (-x["above_median"] / x["total"], -x["above_median"]))[:10]


def peers(posts, groups):
    """Match on both topic and format. Keep each peer's baseline separate."""
    def pairs(row):
        return {(t, row["type"]) for t in row["topics"]}

    def size(rows):
        sizes = [r["followers"] for r in rows if r["followers"]]
        return median(sizes) if sizes else None

    own = {pair for p in posts for pair in pairs(p)}
    audience = size(posts)
    out = []
    for name, rows in groups.items():
        common = own & {pair for p in rows for pair in pairs(p)}
        other = size(rows)
        if not common or len(rows) < 3 or (other and audience and not .5 <= other / audience <= 2):
            continue
        left = [r for r in posts if pairs(r) & common]
        right = [r for r in rows if pairs(r) & common]
        if min(len(left), len(right)) < 2:
            continue
        base = median(p["value"] for p in right)
        best = max(right, key=lambda p: p["value"])
        out.append(dict(handle=name, followers=other, size_checked=bool(other and audience),
                        shared=sorted(common), my_count=len(left), my_median=median(p["value"] for p in left),
                        peer_count=len(right), peer_median=base,
                        example=example(best) if best["value"] > base else None))
    return sorted(out, key=lambda x: (-x["size_checked"], -x["peer_count"], x["handle"]))[:5]


PROMPTS = {
    "en": [
        ("A closer look", "Can you spot the key detail in {topic}?",
         ["Start on the detail.", "Pull back to reveal the whole scene.", "Replay the detail with a pointer."]),
        ("Two versions", "Which version of {topic} would you pick?",
         ["Show A and B in the same framing.", "Label the one change.", "Ask for a vote and a reason."]),
        ("First attempt", "Where would you start with {topic}?",
         ["Open on the actual outcome.", "Show one step in real time.", "Freeze on the point to check."])],
    "ru": [
        ("Крупный план", "Тема — {topic}. Заметили главную деталь?",
         ["Начните с детали.", "Откройте весь кадр.", "Повторите крупный план и отметьте деталь стрелкой."]),
        ("Два варианта", "Тема — {topic}. Какой вариант выберете?",
         ["Снимите А и Б с одного ракурса.", "Подпишите одно изменение.", "Попросите выбрать и объяснить выбор."]),
        ("Первая попытка", "Тема — {topic}. С чего начать?",
         ["Покажите результат.", "Снимите один шаг без ускорения.", "Остановите кадр в момент проверки."])]
}


def ideas(examples, baseline, shared, language, comparisons):
    results = []
    linked = [post for post in examples if post["url"]]
    samples = linked or examples
    for i, (title, hook, steps) in enumerate(PROMPTS[language]):
        post = samples[i % len(samples)]
        evidence = next((p for p in shared if p["feature"] == "topic" and p["label"] in post["topics"]), None)
        topic = evidence["label"] if evidence else next(iter(post["topics"]), None)
        subject = topic or post["caption"][:60] or f"@{post['handle']} · {post['type']} {post['id']}"
        why = f"@{post['handle']} · {post['value']} {post['metric']} · "
        why += ("медиана " if language == "ru" else "median ") + str(baseline)
        if evidence:
            why += f" · #{topic} · {evidence['above_median']}/{evidence['total']}"
            why += " выше медианы" if language == "ru" else " above median"
        refs = [example(post)]
        peer = next((p["example"] for p in comparisons if p["example"] and p["example"]["url"]
                     and p["example"]["type"] == post["type"] and topic in p["example"]["topics"]), None)
        if peer:
            refs.append(peer)
        prompts = list(steps)
        if ("opening", "number") in features(post):
            hook = ("3 кадра. " if language == "ru" else "3 shots. ") + hook
            prompts = [f"{n}. {step}" for n, step in enumerate(prompts, 1)]
        results.append(dict(title=f"{title} · {subject}", hook=hook.format(topic=subject), steps=prompts,
                            format=post["type"], why=why, examples=refs,
                            above_median=post["value"] > baseline))
    return results


def analyze(rows, owner, metric="views", platform="instagram", language="en"):
    groups, seen, dropped = defaultdict(list), set(), Counter()
    for row in rows:
        try:
            post = normalize(row, platform, metric)
        except ValueError as exc:
            dropped[str(exc)] += 1
            continue
        keys = {(post["handle"], column, post[column]) for column in ("url", "id") if post[column]}
        if keys & seen:
            dropped["duplicate"] += 1
            continue
        seen.update(keys)
        groups[post["handle"]].append(post)
    posts = sorted(groups.pop(owner, []), key=lambda r: -r["value"])
    if not posts or not posts[0]["value"]:
        raise ValueError("No positive measurements for this handle and metric. Check the export or choose another metric")
    baseline = median(post["value"] for post in posts)
    wins = [p for p in posts if p["value"] > baseline]
    weak = len(posts) < 3 or not baseline or not wins
    shared = patterns(posts, wins)
    recommendations = [dict(p, baseline_count=len(posts), handle_median=baseline, low_confidence=weak,
                            breakout=round(p["value"] / baseline, 3) if baseline else None)
                       for p in wins if p["url"]]
    comparisons = peers(posts, groups)
    return dict(handle=owner, platform=platform, metric=metric, count=len(posts), median=baseline,
                above_median=len(wins), low_confidence=weak, skipped=dict(dropped), patterns=shared,
                comparisons=comparisons, ideas=ideas(wins or posts, baseline, shared, language, comparisons),
                posts=posts, recommendations=recommendations,
                caution=("Наблюдения по выборке. Причины не установлены. Сравнивайте публикации одного возраста."
                         if language == "ru" else
                         "Descriptive sample only. No causal inference. Compare posts of similar age."))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("handle")
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-file", type=Path, help="Local authorized CSV or JSON export")
    source.add_argument("--fetch", action="store_true", help="Read linked professional Instagram media online")
    cli.add_argument("--account", help="Instagram professional user ID, defaults to REEL_IG_ACCOUNT_ID")
    cli.add_argument("--limit", type=int, default=20, help="Instagram media page size, 1–25")
    cli.add_argument("--compare", action="append", type=Path, default=[], help="Additional local peer export")
    cli.add_argument("--platform", choices=("instagram", "tiktok"), default="instagram")
    cli.add_argument("--metric", choices=METRICS, default="views")
    cli.add_argument("--lang", choices=("en", "ru"), default="en")
    cli.add_argument("--out", type=Path, help="Fresh private JSON file, default stdout")
    args = cli.parse_args(argv)
    try:
        owner = handle(args.handle)
        if args.out and (args.out.exists() or args.out.is_symlink()):
            raise ValueError("Choose a fresh report filename")
        if args.fetch and (args.platform != "instagram" or not 1 <= args.limit <= 25):
            raise ValueError("Fetch requires Instagram and a limit of 1–25")
        if args.account and not args.fetch:
            raise ValueError("--account requires --fetch")
        others = [r for path in args.compare for r in load(path)
                  if str(author(r)).strip().lower().removeprefix("@") != owner]
        rows = (fetch(owner, args.account or os.getenv("REEL_IG_ACCOUNT_ID"), args.limit, args.metric)
                if args.fetch else load(args.from_file))
        report = analyze(rows + others, owner, args.metric, args.platform, args.lang)
        data = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with open(args.out, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
                file.write(data + "\n")
            print(args.out)
        else:
            print(data)
    except (ValueError, OSError, csv.Error) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
