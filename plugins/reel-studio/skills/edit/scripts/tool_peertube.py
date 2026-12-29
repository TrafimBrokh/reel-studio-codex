"""Read short video metadata from a public PeerTube trending list, without media."""
import argparse
from datetime import datetime, timezone
import json
import re
import time
from urllib.parse import urlencode

from trend_sources import NICHES, read_json

INSTANCES = ("tilvids.com", "framatube.org")
DURATIONS = (60, 90, 180)
MAX_AGE = 6 * 3600
VIDEO_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
# Restrict the query to Creative Commons / public domain options.
QUERY = urlencode({"sort": "-trending", "count": 100, "nsfw": "false", "isLive": "false",
                   "licenceOneOf": list(range(1, 8))}, doseq=True)
PATH = "/api/v1/videos?" + QUERY


def label(row, key, field="label"):
    value = row.get(key)
    value = value.get(field) if isinstance(value, dict) else None
    return value.strip()[:160] if isinstance(value, str) else ""


def video(host, row, position):
    if (not isinstance(row, dict) or row.get("nsfw") is not False or row.get("isLive") is not False
            or row.get("blacklisted") or not isinstance(row.get("privacy"), dict)
            or row["privacy"].get("id") != 1 or not isinstance(row.get("licence"), dict)
            or type(row["licence"].get("id")) is not int or row["licence"]["id"] not in range(1, 8)
            or not label(row, "licence") or not isinstance(row.get("name"), str)
            or not row["name"].strip() or not VIDEO_ID.fullmatch(str(row.get("uuid", "")))
            or type(row.get("duration")) is not int or not 1 <= row["duration"] <= max(DURATIONS)
            or type(row.get("views")) is not int or row["views"] < 0):
        return None
    try:
        date = datetime.fromisoformat(str(row.get("publishedAt")).replace("Z", "+00:00"))
        if date.tzinfo is None:
            return None
        published = date.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        return None
    channel = label(row, "channel", "displayName") or label(row, "channel", "name")
    if not channel:
        return None
    return dict(id=row["uuid"], title=row["name"][:300], channel=channel, licence=label(row, "licence"),
                category=label(row, "category"), views=row["views"], seconds=row["duration"],
                published_utc=published, source_position=position,
                url=f'https://{host}/videos/watch/{row["uuid"]}')


def fetch(host):
    if host not in INSTANCES:
        raise ValueError("Выберите доступный сервер PeerTube")
    try:
        data = read_json(host, PATH)
    except FileNotFoundError:
        raise ValueError("Сервер PeerTube не вернул ленту") from None
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise ValueError("Неизвестный формат ответа PeerTube")
    seen, videos = set(), []
    for position, row in enumerate(data["data"][:100], 1):
        item = video(host, row, position)
        if item and item["id"] not in seen:
            videos.append(item)
            seen.add(item["id"])
    return videos


def report(cache, host, mode, duration=180, niche="all", top=12):
    """Cache per running editor. Filters never enter external requests."""
    if (host not in INSTANCES or mode not in ("read", "auto", "refresh") or duration not in DURATIONS
            or niche not in ("all", *NICHES) or not 1 <= top <= 100):
        raise ValueError("Проверьте сервер, нишу, длительность и размер подборки")
    now = time.time()
    updated, rows = cache.get(host, (None, []))
    warning = ""
    if mode == "refresh" or (mode == "auto" and (updated is None or now - updated >= MAX_AGE)):
        try:
            rows = fetch(host)
            updated = now
            cache[host] = (now, rows)
        except (ValueError, OSError):
            if updated is None:
                raise ValueError("Не удалось загрузить список PeerTube. Попробуйте позже.") from None
            warning = "Обновление не удалось. Показаны сохранённые результаты."
    keywords = set(NICHES[niche][1].split()) if niche != "all" else set()
    videos = []
    for row in rows:
        words = re.findall(r"\w+", (row["title"] + " " + row["category"]).casefold())
        if row["seconds"] <= duration and (not keywords or keywords.intersection(words)):
            videos.append(row)
    stamp = datetime.fromtimestamp(updated, timezone.utc).isoformat() if updated is not None else None
    return dict(source=host, updated_utc=stamp, warning=warning, videos=videos[:top],
                max_seconds=duration, niche=niche)


def handle(session, data):
    if not hasattr(session, "peer_charts"):
        session.peer_charts = {}
    return report(session.peer_charts, data.get("source", INSTANCES[0]), data.get("mode", "read"),
                  data.get("duration", 180), data.get("niche", "all"), top=8)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--source", choices=INSTANCES, default=INSTANCES[0])
    cli.add_argument("--seconds", choices=DURATIONS, type=int, default=180)
    cli.add_argument("--niche", choices=("all", *NICHES), default="all")
    cli.add_argument("--top", type=int, default=12)
    cli.add_argument("--execute", action="store_true")
    args = cli.parse_args(argv)
    try:
        result = report({}, args.source, "refresh" if args.execute else "read",
                        args.seconds, args.niche, args.top)
        if not args.execute:
            result.update(preview=True, endpoint=f"https://{args.source}{PATH}")
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
