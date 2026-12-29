"""Assign unique video references from local, authorised reports and peer exports."""
from collections import defaultdict
import re
from statistics import median


IG = re.compile(r"https://(?:www\.)?instagram\.com/reels?/([a-zA-Z0-9_-]{1,64})/?")
TT = re.compile(r"https://www\.tiktok\.com/@([a-z0-9._]{1,30})/video/([1-9][0-9]{0,20})/?")
METRICS = {"views": "просмотры", "likes": "лайки", "engagement": "вовлечённость",
           "comments": "комментарии", "reach": "охват", "shares": "репосты", "saved": "сохранения"}
STOP = set("the and that for from where this what your are with you how into and для что как это или при вам все его".split())
STUDY = {
    "en": [
        "Time the first reveal. Test your own reveal a beat earlier.",
        "Pause on frame one. What clue could your opening crop leave visible?",
        "Compare the framing before and after the key action. Choose one detail to keep sharp.",
        "Mute the example. Which context would a silent viewer need in your shot?",
        "Count the seconds available to read a label. Try the same check on your own test.",
        "Mark the moment the camera or subject moves. Reframe that beat for your own material.",
        "Watch the last two seconds. Can your viewer answer the closing question in one word?",
    ],
    "ru": [
        "Засеките время до первого показа результата. Попробуйте открыть свой результат чуть раньше.",
        "Остановите первый кадр. Какую подсказку можно оставить в вашем кадре?",
        "Сравните ракурс до и после ключевого действия. Выберите деталь, которую оставите в фокусе.",
        "Выключите звук. Что стоит показать в вашем кадре для понимания контекста?",
        "Замерьте время на чтение надписи. Проверьте тем же способом свой вариант.",
        "Отметьте момент движения камеры или объекта. Подберите свой ракурс для этого момента.",
        "Посмотрите последние две секунды. Можно ли ответить на ваш вопрос одним словом?",
    ],
}


def video_url(url, handle):
    if not isinstance(url, str):
        return None
    ig = IG.fullmatch(url)
    if ig:
        return f"https://www.instagram.com/reel/{ig[1]}/"
    tt = TT.fullmatch(url)
    if tt and tt[1] == handle:
        return f"https://www.tiktok.com/@{tt[1]}/video/{tt[2]}"
    return None


def account(row):
    name = row.get("handle") or row.get("ownerUsername")
    if isinstance(name, str) and re.fullmatch(r"@?[A-Za-z0-9._]{1,30}", name):
        return name.lstrip("@").lower()


def topics(row):
    tags = row.get("topics")
    if not isinstance(tags, list):
        caption = row.get("caption")
        tags = re.findall(r"#(\w+)", caption) if isinstance(caption, str) else []
    return {t.lstrip("#").casefold() for t in tags if isinstance(t, str) and re.fullmatch(r"#?\w{2,64}", t)} - STOP


def keywords(text):
    words = re.findall(r"\w+", text.casefold())
    return (set(words) | {"".join(words)}) - STOP


def count(value):
    return type(value) is int and 0 <= value < 2**63


def scored(metric, value, baseline, n, origin):
    return {"metric": metric, "value": value, "median": baseline, "count": n,
            "lift": round(value / baseline, 3), "baseline": origin}


def recommendations(report):
    if not isinstance(report, dict) or not isinstance(report.get("recommendations"), list):
        raise ValueError("Expected a trends report with recommendations")
    for row in report["recommendations"]:
        if not isinstance(row, dict) or row.get("low_confidence") is not False:
            continue
        handle = account(row)
        url = video_url(row.get("url"), handle)
        if not url:
            continue
        performance = None
        if any(key in row for key in ("metric", "value", "handle_median", "baseline_count", "breakout")):
            metric, value = row.get("metric"), row.get("value")
            baseline, n = row.get("handle_median"), row.get("baseline_count")
            if not (handle and isinstance(metric, str) and metric in METRICS and count(value)
                    and type(baseline) in (float, int) and .5 <= baseline < value and count(n) and n >= 3):
                continue
            performance = scored(metric, value, baseline, n, "report")
        yield url, {"topics": topics(row), "performance": performance, "handle": handle}


def peer_index(data, wanted):
    """Keep distinct same-topic videos. Give every account one vote, regardless of posting rate."""
    if isinstance(data, dict):
        data = data.get("items", data.get("posts"))
    if not isinstance(data, list):
        raise ValueError("Expected --peers JSON array or object with items or posts")
    groups = defaultdict(lambda: defaultdict(list))
    sizes, seen = {}, set()
    for row in data:
        if not isinstance(row, dict):
            continue
        handle = account(row)
        url = video_url(row.get("url") or row.get("permalink"), handle)
        size = row.get("followers")
        value = row.get("views", row.get("videoViewCount"))
        if not (url and handle and url not in seen and count(size) and size and count(value)):
            continue
        seen.add(url)
        platform = "instagram" if IG.fullmatch(url) else "tiktok"
        key = platform, handle
        if key in sizes and sizes[key] != size:
            raise ValueError("Use one follower count per account and platform in --peers")
        sizes[key] = size
        for topic in sorted(topics(row) & wanted):
            groups[platform, topic][handle].append((url, value))
    return groups, sizes


def similar(size, target):
    return size * 2 >= target and size <= target * 2


def peer_candidates(groups, sizes, target):
    for (platform, topic), accounts in groups.items():
        for handle, posts in accounts.items():
            if len(posts) < 4 or (target and not similar(sizes[platform, handle], target)):
                continue
            # Median of the other videos, excluding the candidate itself.
            posts.sort(key=lambda pair: pair[1])
            n = len(posts) - 1
            for i, (url, value) in enumerate(posts):
                base = median(posts[k + (k >= i)][1] for k in {(n - 1) // 2, n // 2})
                if 0 < base < value:
                    yield url, {"topics": {topic}, "handle": handle,
                                "performance": scored("views", value, base, n, "other_posts")}


def compare(item, url, topic, groups, sizes, target):
    handle = item["handle"]
    platform = "instagram" if IG.fullmatch(url) else "tiktok"
    size = sizes.get((platform, handle))
    if not size or item["performance"]["metric"] != "views":
        return None
    center = target or size
    if not similar(size, center):
        return None
    others = [median(v for _, v in posts) for owner, posts in groups[platform, topic].items()
              if owner != handle and len(posts) >= 3 and similar(sizes[platform, owner], center)]
    if len(others) >= 3 and median(others) > 0:
        return dict(scored("views", item["performance"]["value"], median(others), len(others), "peer_accounts"),
                    target_followers=center, reference_followers=size)


def assign(plan, report, peers, target):
    if target is not None and (not count(target) or not target or peers is None):
        raise ValueError("Use --followers with --peers and a positive follower count")
    evidence = {row["id"]: row for row in plan["evidence"]}
    terms = []
    for day in plan["days"]:
        row = evidence[day["source_id"]]
        terms.append(keywords(row["quote"]) | keywords(row["section"]) | keywords(plan["product"]))
    wanted = set.union(*terms)
    groups, sizes = peer_index(peers if peers is not None else [], wanted)
    candidates = {}
    if report is not None:
        for url, item in recommendations(report):
            if item["topics"] & wanted and (not target or similar(
                    sizes.get(("instagram" if IG.fullmatch(url) else "tiktok", item["handle"]), 0), target)):
                candidates.setdefault(url, item)
    for url, item in peer_candidates(groups, sizes, target):
        if not candidates.get(url, {}).get("performance"):
            candidates[url] = item

    def priority(url):
        performance = candidates[url]["performance"]
        return -(performance["lift"] if performance else 0)

    # Find a distinct example for the most days, without spending a scarce link
    # where another equally relevant one would do. Legacy links only fill gaps.
    selected = {}
    for measured in (True, False):
        options = [sorted((url for url, item in candidates.items() if bool(item["performance"]) == measured
                           and item["topics"] & words), key=priority) for words in terms]

        def place(i, visited):
            for url in options[i]:
                if url not in selected:
                    selected[url] = i
                    return True
            for url in options[i]:
                if url in visited:
                    continue
                visited.add(url)
                if place(selected[url], visited):
                    selected[url] = i
                    return True
            return False

        for i in range(len(terms)):
            if i not in selected.values():
                place(i, set())
    for day in plan["days"]:
        day["reference_status"] = "missing"
    for url, i in selected.items():
        day, item = plan["days"][i], candidates[url]
        topic = sorted(item["topics"] & terms[i], key=lambda s: (-len(s), s))[0]
        day["inspiration"] = {"url": url, "topic": topic}
        day["reference_prompt"] = STUDY[plan["language"]][i]
        day["reference_status"] = "unverified"
        if item["performance"]:
            day["reference_status"] = "above_median"
            day["performance"] = dict(item["performance"], handle=item["handle"])
            comparison = compare(item, url, topic, groups, sizes, target)
            if comparison:
                day["peers"] = comparison


def summary(day, ru):
    if "inspiration" not in day:
        return "Нет подходящего примера." if ru else "No matching example."
    if "performance" not in day:
        return "Результат не подтверждён." if ru else "Unverified performance."
    item = day["performance"]
    metric = METRICS[item["metric"]] if ru else item["metric"]
    own = "медиана аккаунта" if ru else "account median"
    text = (f"{metric} {item['value']} · {own} {item['median']:g} "
            f"(n={item['count']}) · {item['lift']:g}×")
    if "peers" not in day:
        return text + (" · Нет сопоставимых данных." if ru else " · Insufficient peer data.")
    peers = day["peers"]
    label = "медиана похожих аккаунтов" if ru else "peer median"
    size = "подписчиков" if ru else "followers"
    return (f"{text} · {label} {peers['median']:g} (n={peers['count']}, "
            f"0.5–2× {peers['target_followers']} {size}) · {peers['lift']:g}×")
