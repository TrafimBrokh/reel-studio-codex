"""Local publication review, wall-clock suggestions and private iCalendar reminders."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone as tz
import re
import unicodedata
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from publish_copy import contains_phrase


def local_day(value, flag):
    """Accept only a calendar date, including on Python versions that parse ISO week dates."""
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value:
            return day
    except (TypeError, ValueError):
        pass
    raise ValueError(f"Use YYYY-MM-DD for {flag}")


def slots(start, timezone, count, interval_days):
    """Keep the same local hour across offset changes. Reject gaps and repeats."""
    if not isinstance(start, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", start):
        raise ValueError("Use a local start in YYYY-MM-DDTHH:MM format")
    if type(count) is not int or not 1 <= count <= 1000:
        raise ValueError("Expected 1 to 1000 slots")
    if type(interval_days) is not int or not 1 <= interval_days <= 365:
        raise ValueError("Expected 1 to 365 days between slots")
    if (not isinstance(timezone, str) or len(timezone) > 128
            or timezone.split("/", 1)[0].lower() in {"localtime", "posixrules", "posix", "right"}
            or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", timezone)):
        raise ValueError("Use an IANA timezone such as Europe/London")
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, OSError, ValueError):
        raise ValueError(f"Unknown IANA timezone: {timezone}") from None

    first = datetime.fromisoformat(start)
    result = []
    try:
        for i in range(count):
            local = (first + timedelta(days=i * interval_days)).replace(tzinfo=zone)
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                raise ValueError(f"Ambiguous or nonexistent local time {local:%Y-%m-%d %H:%M} in {timezone}")
            utc = local.astimezone(tz.utc).isoformat().replace("+00:00", "Z")
            result.append({"local": local.isoformat(), "utc": utc, "timezone": timezone})
    except OverflowError:
        raise ValueError("Schedule exceeds the supported date range") from None
    return result


def _normal(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def publication_review(posts, launch_date=None):
    """Check final platform drafts. A date conflict blocks output, other issues stay editable."""
    launch = local_day(launch_date, "--launch-date") if launch_date is not None else None
    descriptions = [_normal(p["description"]) for p in posts]
    description_counts = Counter(descriptions)
    tag_sets = [(p["platform"], frozenset(_normal(t) for t in p["hashtags"])) for p in posts]
    tag_counts = Counter(tag_sets)
    issues = {}
    for post, description, tag_set in zip(posts, descriptions, tag_sets):
        ident = post["id"]
        phase = post.get("phase")
        flags = []
        if launch is None:
            if phase in ("prelaunch", "launch"):
                flags.append("launch_date_missing")
        elif not post.get("slot"):
            flags.append("slot_missing")
        else:
            day = local_day(post["slot"]["local"][:10], "slot")
            if phase == "prelaunch" and day >= launch:
                raise ValueError(f"{ident} prelaunch slot must be before --launch-date")
            if phase != "prelaunch" and day < launch:
                raise ValueError(f"{ident} precedes --launch-date. Only prelaunch drafts may precede launch")
        if description_counts[description] > 1:
            flags.append("duplicate_description")
        tag_count = len(post["hashtags"])
        if not 3 <= tag_count <= 5 or tag_count < post.get("tag_count", 3):
            flags.append("tag_count")
        if tag_count >= 3 and tag_counts[tag_set] > 1:
            flags.append("repeated_tags")
        keyword = post.get("cta_keyword")
        if keyword and not contains_phrase(post["description"], keyword):
            flags.append("cta_keyword_missing")
        if flags:
            issues[ident] = flags
    return {"ready_for_review": bool(posts) and not issues, "launch_date": launch_date, "issues": issues}


_REVIEW_NOTES = {
    "launch_date_missing": ("Confirm the launch date.", "Уточните дату запуска."),
    "slot_missing": ("Choose a local time to check the launch date.", "Выберите время для сверки с датой запуска."),
    "duplicate_description": ("Write a distinct description.", "Подготовьте отдельную подпись."),
    "tag_count": ("Check the requested number of tags.", "Проверьте количество тегов."),
    "repeated_tags": ("Vary the tag set on this platform.", "Измените набор тегов для этой площадки."),
    "cta_keyword_missing": ("Include the CTA keyword in the description.", "Добавьте в подпись слово для отклика."),
}


def listing_text(kit):
    """Render a compact review list. Keep free-form metadata out of active Markdown and ICS."""
    ru = kit["language"] == "ru"
    review = kit["review"]
    lines = ["# План публикаций" if ru else "# Publication plan", "",
             ("Черновики. Ничего не опубликовано и не запланировано. Получите разрешение на запуск."
              if ru else "Drafts. Nothing posted or scheduled. Confirm launch approval separately."), ""]
    count = len(review["issues"])
    total = len(kit["posts"])
    lines += [(f"Требуют проверки · {count} из {total}" if ru else f"Flagged drafts · {count} of {total}"), ""]
    if review["launch_date"]:
        launch = local_day(review["launch_date"], "--launch-date")
        lines += [("Дата запуска · " if ru else "Launch date · ") + launch.isoformat(), ""]
    for post in kit["posts"]:
        ident = post["id"]
        if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", ident):
            raise ValueError("Invalid publication id")
        lines += [f"## {ident}", ""]
        slot = post["slot"]
        when = (f"{slot['local']} · {slot['timezone']} · {slot['utc']}" if slot
                else ("Время не выбрано" if ru else "No time selected"))
        for label, value in (
                ("Время" if ru else "Time", when),
                ("Файл" if ru else "File", post["file"]),
                ("Заголовок" if ru else "Title", post["title"]),
                ("Этап" if ru else "Phase", post.get("phase")),
                ("Рынок" if ru else "Market", post.get("market")),
                ("Слово для отклика" if ru else "CTA keyword", post.get("cta_keyword")),
                ("Геометка" if ru else "Location", post.get("geotag")),
                ("Теги" if ru else "Tags", f"{len(post['hashtags'])}/{post.get('tag_count', 3)} "
                 + " ".join(post["hashtags"]))):
            if value:
                lines.extend("    " + line for line in f"{label} · {value}".splitlines())
        lines.append("")
        for flag in review["issues"].get(ident, []):
            english, russian = _REVIEW_NOTES[flag]
            lines.append("- " + (russian if ru else english))
        lines.append("")
    return "\n".join(lines)


def _escape(text):
    text = re.sub(r"\r\n?|\u2028|\u2029", "\n", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", " ", text)
    return re.sub(r"([\\,;])", r"\\\1", text).replace("\n", "\\n")


def _fold(line):
    """RFC 5545 counts UTF-8 bytes including each continuation space."""
    parts = [""]
    size = 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            parts.append(" ")
            size = 1
        parts[-1] += char
        size += width
    return "\r\n".join(parts)


def calendar_text(posts, language="en", stamp=None):
    """Use a validated original DTSTAMP when rechecking an existing private reminder file."""
    if stamp is None:
        stamp = datetime.now(tz.utc).strftime("%Y%m%dT%H%M%SZ")
    elif not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", stamp):
        raise ValueError("Expected UTC stamp YYYYMMDDTHHMMSSZ")
    else:
        datetime.strptime(stamp, "%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Reel Studio//Publishing drafts//EN"]
    for post in posts:
        slot = post["slot"]
        utc = slot["utc"]
        if (not isinstance(utc, str) or len(utc) != 20
                or datetime.fromisoformat(utc[:-1]).isoformat() + "Z" != utc):
            raise ValueError("Expected a UTC slot from slots()")
        start = utc.replace("-", "").replace(":", "")
        key = (post["id"], post["platform"], post["title"], post.get("caption"), utc)
        uid = uuid.uuid5(uuid.NAMESPACE_URL, repr(("reel-studio", key)))
        label = "Черновик" if language == "ru" else "Draft"
        note = "Напоминание без публикации." if language == "ru" else "This reminder does not publish the post."
        summary = _escape(f"{label} · {post['platform']} · {post['title']}")
        description = _escape(f"{slot['local']} ({slot['timezone']}). {note}")
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@reelstudio.local", f"DTSTAMP:{stamp}",
                      f"DTSTART:{start}", "DURATION:PT15M", f"SUMMARY:{summary}", f"DESCRIPTION:{description}",
                      "CLASS:PRIVATE", "STATUS:TENTATIVE", "TRANSP:TRANSPARENT", "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
