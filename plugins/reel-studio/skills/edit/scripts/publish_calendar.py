"""Local wall-clock publishing suggestions and private iCalendar reminders."""
from datetime import datetime, timedelta, timezone as tz
import re
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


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


def calendar_text(posts, language="en"):
    stamp = datetime.now(tz.utc).strftime("%Y%m%dT%H%M%SZ")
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
