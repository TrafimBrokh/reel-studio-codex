"""Draft seven Instagram Reels briefs and a private calendar from a niche or product page."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
from html import escape
from html.parser import HTMLParser
import http.client
import ipaddress
import json
from pathlib import Path
import re
import socket
import ssl
from urllib.parse import urlsplit
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from plan_niche import prompts
from plan_references import assign, summary
from plan_view import pages


LIMIT = 2 * 1024 * 1024


def read_text(stream):
    data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Input exceeds 2 MiB")
    return data.decode("utf-8-sig")


def local_text(path):
    if not path.is_file():
        raise ValueError("Expected a regular file")
    with path.open("rb") as stream:
        return read_text(stream)


class PublicPage(http.client.HTTPSConnection):
    """Connect to a checked numeric address, keeping the hostname for TLS and Host."""
    def connect(self):
        rows = socket.getaddrinfo(self.host, 443, socket.AF_INET, socket.SOCK_STREAM)
        addresses = [ipaddress.IPv4Address(row[4][0]) for row in rows]
        special = (ipaddress.ip_network("192.0.0.0/24"), ipaddress.ip_network("192.88.99.0/24"))
        if not addresses or any(not ip.is_global or ip.is_multicast or any(ip in net for net in special)
                                for ip in addresses):
            raise ValueError("Expected public IPv4 addresses only")
        context = ssl.create_default_context()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.timeout)
            sock.connect((str(addresses[0]), 443))
            self.sock = context.wrap_socket(sock, server_hostname=self.host)


def fetch(url):
    if not re.fullmatch(r"https://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,63}(?::443)?(?:/[^?#\\\s]*)?", url):
        raise ValueError("Use direct HTTPS without credentials, query or fragment")
    parts = urlsplit(url)
    if (not url.isascii() or not url.isprintable() or parts.path.startswith("//")
            or parts.hostname.endswith((".local", ".internal", ".localhost", ".arpa"))):
        raise ValueError("Use a public HTTPS domain and percent-encoded path")
    conn = PublicPage(parts.hostname, timeout=10)
    try:
        conn.request("GET", parts.path or "/", headers={"Accept": "text/html", "User-Agent": "ReelStudio/1"})
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}. Supply the final product page or a saved copy.")
            if response.headers.get_content_type() != "text/html":
                raise ValueError("Expected an HTML product page")
            return read_text(response)
    except (OSError, http.client.HTTPException):
        raise ValueError("Could not retrieve page. Try a saved copy.") from None
    finally:
        conn.close()


def clean(text):
    return " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())


class Page(HTMLParser):
    # Extract short complete passages only. Never fetch linked resources or run scripts.
    blocks = {"title", "h1", "h2", "h3", "li", "p", "dd"}
    skip = {"script", "style", "template", "svg", "nav", "footer", "noscript", "form", "iframe"}
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.records = []
        self.hidden = []
        self.block = None
        self.buffer = []

    def flush(self):
        if self.block:
            self.records.append((self.block, clean("".join(self.buffer))))
        self.block = None
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.hidden or tag in self.skip or "hidden" in attrs or attrs.get("aria-hidden") == "true":
            if tag not in self.void:
                self.hidden.append(tag)
            return
        if tag in self.blocks:
            self.flush()
            self.block = tag
        elif tag == "br":
            self.buffer.append(" ")
        elif tag == "meta":
            key = (attrs.get("name") or attrs.get("property") or "").lower()
            if key in {"description", "og:description", "og:title", "og:site_name"}:
                self.records.append((key, clean(attrs.get("content") or "")))

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag == self.block:
            self.flush()

    def handle_data(self, data):
        if self.block and not self.hidden:
            self.buffer.append(data)


def extract(text, product=None, plain=False):
    if plain:
        records = [("line " + str(i), clean(s)) for i, s in enumerate(text.splitlines(), 1) if s.strip()]
        # A text header stays separate from the copy even with a display-name override.
        detected = records.pop(0)[1] if records else ""
    else:
        page = Page()
        try:
            page.feed(text)
            page.close()
        except AssertionError:
            raise ValueError("Malformed HTML. Supply plain text instead.") from None
        page.flush()
        records = page.records
        detected = next((s for key in ("h1", "og:title", "title", "og:site_name")
                         for tag, s in records if key == tag and 0 < len(s) <= 64), "")
    product = clean(product) if product else detected
    if not product or len(product) > 64:
        raise ValueError("Supply the product label with --product (1–64 characters)")
    passages, headings = [], []
    section = ""
    seen = {product.casefold(), detected.casefold()}
    for tag, quote in records:
        heading = tag in {"h1", "h2", "h3"}
        if heading:
            section = quote if tag != "h1" and len(quote) <= 60 else ""
        if (tag in {"title", "og:title", "og:site_name"} or not 6 <= len(quote) <= 280
                or quote.casefold() in seen or not any(c.isalpha() for c in quote)):
            continue
        if re.search(r"\b(cookies?|privacy policy|copyright|политика конфиденциальности)\b", quote, re.I):
            continue
        seen.add(quote.casefold())
        if heading:
            headings.append({"selector": tag, "quote": quote, "section": ""})
        else:
            passages.append({"selector": tag, "quote": quote, "section": section})
        if len(passages) == 7:
            break
    evidence = (passages or headings)[:7]
    for i, item in enumerate(evidence, 1):
        item["id"] = f"S{i}"
    if not evidence:
        raise ValueError("No short product passages found. Supply approved copy as a .txt file.")
    return product, evidence


# Each row sets an angle, success metric, two openings, four shots and an action.
ANGLES = {
    "en": [
        ("First look", "Comments", "What does {p} actually do?", "Where would you start with {p}?",
         "Reveal the name on the product or its homepage.", "Highlight the exact line on the page.",
         "Film one real example that illustrates the line.", "Return to the first frame.",
         "What would you try first?"),
        ("Guess the detail", "Replays", "Can you spot the clue?", "Guess what this close-up shows.",
         "Fill the frame with a tiny detail.", "Reveal the line one phrase at a time.",
         "Pull back to show where the detail fits.", "Cut back to the original crop.",
         "Watch again and look for the clue."),
        ("One take", "Saves", "Can we show it in one take?", "One shot. Watch the whole step.",
         "Hold on the starting state.", "Point to the relevant words on the product page.",
         "Keep the whole action in frame at normal speed.", "Hold on the actual end state.",
         "Save this for your next try."),
        ("One question", "Comments", "What does this line mean?", "Would you read it the same way?",
         "Put a question mark beside the phrase.", "Read the line with the surrounding context visible.",
         "Cut to a concrete example and mark what it shows.", "Freeze on the detail in question.",
         "Which detail still needs explaining?"),
        ("Pause and check", "Saves", "Before you pick {p}, pause here.", "Would this matter to you?",
         "Stop the scroll on the product page.", "Underline the key phrase without hiding conditions.",
         "Put the text and a real example side by side.", "Hold both views for a screenshot.",
         "Save this for your shortlist."),
        ("Two perspectives", "Shares", "Same moment. Which view helps?", "Wide shot or close-up?",
         "Flash the wide shot, then a tight crop.", "Use the line as a title over the wide shot.",
         "Replay the same moment in close-up.", "Place both views together.",
         "Send this to someone comparing options."),
        ("Choose the follow-up", "Comments", "What should we test with {p}?", "You pick the next shot.",
         "Show the product and two blank option cards.", "Pin the line above the two cards.",
         "Label A for a walkthrough and B for a detail shot.", "Frame both choices side by side.",
         "Vote A for a walkthrough or B for a close-up."),
    ],
    "ru": [
        ("Знакомство", "Комментарии", "Что умеет {p}?", "С чего начать знакомство с {p}?",
         "Покажите название на продукте или сайте.", "Выделите точную цитату на странице.",
         "Снимите реальный пример, который иллюстрирует цитату.", "Вернитесь к первому кадру.",
         "Что бы вы попробовали первым делом?"),
        ("Угадайте деталь", "Повторные просмотры", "Видите подсказку?", "Что здесь снято крупным планом?",
         "Заполните кадр одной деталью.", "Покажите цитату по частям.",
         "Отведите камеру и покажите деталь целиком.", "Вернитесь к исходному крупному плану.",
         "Пересмотрите начало и найдите подсказку."),
        ("Один дубль", "Сохранения", "Получится показать за один дубль?", "Посмотрите весь процесс без склеек.",
         "Зафиксируйте исходное состояние.", "Укажите на нужные слова на сайте.",
         "Снимите действие целиком без ускорения.", "Задержитесь на реальном результате.",
         "Сохраните, чтобы потом повторить."),
        ("Один вопрос", "Комментарии", "Что значит эта фраза?", "А как вы это поняли?",
         "Поставьте знак вопроса рядом с фразой.", "Прочитайте цитату, оставив в кадре весь абзац.",
         "Покажите пример и обведите нужную деталь.", "Остановите кадр на этой детали.",
         "Что ещё стоит объяснить?"),
        ("Стоп-кадр", "Сохранения", "Выбираете {p}? Задержитесь здесь.", "Для вас это важно?",
         "Остановите прокрутку страницы.", "Подчеркните ключевые слова, сохранив условия в кадре.",
         "Покажите текст рядом с реальным примером.", "Дайте зрителю время сделать скриншот.",
         "Сохраните, чтобы сравнить с другими вариантами."),
        ("Два ракурса", "Репосты", "С какого ракурса понятнее?", "Общий план или крупный?",
         "Быстро смените общий план на крупный.", "Наложите цитату на общий план.",
         "Повторите тот же момент крупным планом.", "Покажите оба ракурса рядом.",
         "Отправьте тому, кто сейчас выбирает."),
        ("Выбор зрителя", "Комментарии", "Что проверим у {p}?", "Следующий кадр выбираете вы.",
         "Покажите продукт и две пустые карточки.", "Закрепите цитату над карточками.",
         "Подпишите А для показа по шагам и Б для крупного плана.", "Оставьте оба варианта в кадре.",
         "Напишите А за показ по шагам или Б за крупный план."),
    ],
}


def slot(day, hour, zone):
    dt = datetime.combine(day, hour, zone)
    if dt.utcoffset() != dt.replace(fold=1).utcoffset():
        raise ValueError(f"Choose another --time due to a clock change on {day}")
    return dt


def make_plan(args):
    zone = ZoneInfo(args.tz)
    hour = time.fromisoformat(args.time) if re.fullmatch(r"\d\d:\d\d", args.time) else None
    if not hour:
        raise ValueError("Use --time HH:MM")
    start = date.fromisoformat(args.start) if args.start else datetime.now(zone).date() + timedelta(days=1)
    dates = [slot(start + timedelta(days=i), hour, zone) for i in range(7)]
    report = json.loads(local_text(args.trends)) if args.trends else None
    peers = json.loads(local_text(args.peers)) if getattr(args, "peers", None) else None
    if (args.trends and report is None) or (getattr(args, "peers", None) and peers is None):
        raise ValueError("Expected a JSON report or peer dataset")
    niche = getattr(args, "niche", None)
    if niche is not None:
        product = clean(niche)
        if not 1 <= len(product) <= 120 or not any(c.isalnum() for c in product):
            raise ValueError("Supply a niche of 1–120 characters with at least one letter or digit")
        if args.product is not None:
            raise ValueError("Use --product only with --page or --url")
        origin = "Тема от автора" if args.lang == "ru" else "Creator's topic"
        evidence = [{"quote": product, "section": "", "id": "N1", "selector": "niche"}]
        ideas = prompts(product, args.lang)
    else:
        body = fetch(args.url) if args.url else local_text(args.page)
        product, evidence = extract(body, args.product, args.page and args.page.suffix.lower() == ".txt")
        origin = args.url or args.page.name
    days = []
    for i, dt in enumerate(dates):
        source = evidence[i % len(evidence)]
        if niche is not None:
            idea, line_two = ideas[i]
            attribution = line_two if "{p}" in idea[2] else f"{product} · {line_two}"
        else:
            idea = ANGLES[args.lang][i]
            line_two = source["quote"]
            attribution = (f"Со страницы {product} — «{line_two}»" if args.lang == "ru"
                           else f"From the {product} page — “{line_two}”")
        angle, metric, hook, alternate, *visuals, cta = idea
        hook = hook.format(p=product)
        if source["section"]:
            angle += " · " + source["section"]
        shots = []
        at = 0
        for visual, line in zip(visuals, [hook, line_two, "", cta]):
            duration = max(3, (len(line) + 13) // 14) if line else 6
            shots.append({"start": at, "end": at + duration, "visual": visual, "line": line})
            at += duration
        day = {"date": dt.date().isoformat(), "time": args.time, "angle": angle, "metric": metric,
               "hook": hook, "alternate_hook": alternate.format(p=product), "source_id": source["id"],
               "shots": shots, "duration": at, "cta": cta, "caption": f"{hook}\n{attribution}\n{cta}"}
        days.append(day)
    plan = {"product": product, "source": origin, "platform": "Instagram Reels",
            "language": args.lang, "timezone": args.tz, "evidence": evidence, "days": days}
    if niche is not None:
        plan["niche"] = product
    assign(plan, report, peers, getattr(args, "followers", None))
    return plan


def md(text):
    # Prevent arbitrary markup or automatic image embeds in rendered briefs.
    return re.sub(r"([\\`*_\[\]#!|~])", r"\\\1", escape(clean(text), quote=False))


def brief(plan):
    ru = plan["language"] == "ru"
    labels = (("Метрика", "Вступление Б", "Подпись", "Референс", "Источники", "сек") if ru else
              ("Metric", "Alternate hook", "Caption", "Reference", "Sources", "sec"))
    metric, alt, caption, ref, sources, sec = labels
    notice = ("Черновик. Время предложено для проверки гипотезы. Публикаций нет. Проверьте цитаты и условия."
              if ru else "Draft only. Times are hypotheses. Nothing is scheduled. Check quotes and conditions.")
    if "niche" in plan:
        notice = ("Черновик по заданной теме. Показывайте только то, что проверили. Публикаций нет."
                  if ru else "Draft from your topic. Show only what you verified. Nothing is scheduled.")
    lines = [f"# {md(plan['product'])} · {plan['platform']} · {md(plan['timezone'])}", "", notice, ""]
    if "niche" not in plan and len(plan["evidence"]) < 7:
        lines.extend(["Цитаты повторяются в разных сюжетах." if ru else "Some angles reuse the same passage.", ""])
    for day in plan["days"]:
        lines += [f"## {day['date']} · {day['time']} · {md(day['angle'])} · {day['duration']} {sec}", "",
                  f"{metric} — {day['metric']} · {day['source_id']}", "",
                  f"**{alt}** — {md(day['alternate_hook'])}", ""]
        for shot in day["shots"]:
            line = " **" + md(shot["line"]) + "**" if shot["line"] else ""
            lines.append(f"- {shot['start']}–{shot['end']} {sec} · {shot['visual']}{line}")
        lines += ["", f"**{caption}**", "", "  \n".join(md(s) for s in day["caption"].splitlines()), ""]
        if "inspiration" in day:
            item = day["inspiration"]
            lines += [f"{ref} · {md(item['topic'])} · {item['url']}", "", day["reference_prompt"], ""]
        lines += [summary(day, ru), ""]
    lines += [f"## {sources}", "", md(plan["source"]), ""]
    for item in plan["evidence"]:
        lines.append(f"- {item['id']} ({item['selector']}) · {md(item['quote'])}")
    return "\n".join(lines) + "\n"


def folded(text):
    parts = [""]
    size = 0
    for char in text:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            parts.append(" ")
            size = 1
        parts[-1] += char
        size += width
    return "\r\n".join(parts)


def ics_text(text):
    return re.sub(r"([\\,;])", r"\\\1", clean(text))


def calendar(plan):
    zone = ZoneInfo(plan["timezone"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Reel Studio//Weekly briefs//EN"]
    draft = "Черновик" if plan["language"] == "ru" else "Draft"
    label = ics_text(plan["product"])
    for day in plan["days"]:
        dt = slot(date.fromisoformat(day["date"]), time.fromisoformat(day["time"]), zone)
        utc = dt.astimezone(timezone.utc)
        uid = uuid.uuid5(uuid.NAMESPACE_URL, f"{label}|{plan['source']}|{utc}|{plan['language']}")
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@reelstudio.local", f"DTSTAMP:{stamp}",
                      utc.strftime("DTSTART:%Y%m%dT%H%M%SZ"), "DURATION:PT15M",
                      f"SUMMARY:{draft} · Reels · {label} · {ics_text(day['angle'])}",
                      f"DESCRIPTION:plan.md · {day['date']} · {day['source_id']} · {day['metric']}",
                      "CLASS:PRIVATE", "STATUS:TENTATIVE", "TRANSP:TRANSPARENT", "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return ("\r\n".join(folded(s) for s in lines) + "\r\n").encode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--page", type=Path, help="Local UTF-8 HTML or .txt file")
    source.add_argument("--url", help="Fetch one direct public HTTPS product page")
    source.add_argument("--niche", help="Topic for an offline week of original filming prompts")
    parser.add_argument("--product", help="Override the product label")
    parser.add_argument("--lang", choices=["en", "ru"], default="en")
    parser.add_argument("--start", help="First day YYYY-MM-DD (default tomorrow)")
    parser.add_argument("--time", default="18:00", help="Proposed local time HH:MM")
    parser.add_argument("--tz", default="UTC", help="IANA timezone")
    parser.add_argument("--trends", type=Path, help="Optional local trends recommendations JSON")
    parser.add_argument("--peers", type=Path, help="Authorised JSON video data with followers, topics and views")
    parser.add_argument("--followers", type=int, help="Compare accounts within 0.5–2× this audience size")
    parser.add_argument("--viewer-url", help="Trusted static HTTPS viewer location to build a share link. No upload")
    parser.add_argument("--out", type=Path, required=True, help="New folder for HTML, JSON, Markdown and calendar")
    args = parser.parse_args(argv)
    try:
        if args.out.exists() or args.out.is_symlink():
            raise ValueError("Choose a new --out folder")
        plan = make_plan(args)
        ics = calendar(plan)
        views = pages(plan, args.viewer_url)
        args.out.mkdir(mode=0o700, parents=True)
        (args.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.out / "plan.md").write_text(brief(plan), encoding="utf-8")
        (args.out / "week.ics").write_bytes(ics)
        for filename, text in views.items():
            (args.out / filename).write_text(text, encoding="utf-8")
    except (OSError, ValueError, ZoneInfoNotFoundError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps({"folder": str(args.out), "briefs": 7, "passages": len(plan["evidence"]),
                      "open": (args.out / "plan.html").resolve().as_uri(),
                      "share_link_file": str(args.out / "share-link.txt") if args.viewer_url else None,
                      "published": False,
                      "references": sum("inspiration" in day for day in plan["days"]),
                      "above_median": sum("performance" in day for day in plan["days"]),
                      "peer_comparisons": sum("peers" in day for day in plan["days"])}))


if __name__ == "__main__":
    main()
