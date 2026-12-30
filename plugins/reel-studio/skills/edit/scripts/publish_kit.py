"""Prepare local Instagram Reels, TikTok and YouTube Shorts drafts. Never publish."""
import argparse
from collections import Counter, namedtuple
from datetime import date
import json
from pathlib import Path
import re
import shutil
import unicodedata

from caption_emphasis import FILLERS
from project import FRAME_RATES, integer, number, snap_clip
from publish_calendar import calendar_text, listing_text, local_day, publication_review, slots
from publish_copy import contains_phrase, copy_lines, descriptions, line_key
from tracks import clean_states


PLATFORMS = {"instagram": "Instagram Reels", "tiktok": "TikTok", "youtube": "YouTube Shorts"}
PHASES = ("prelaunch", "launch", "evergreen")
Source = namedtuple("Source", "lines topic cta", defaults=[None, None])
STOP = FILLERS.union("""
save comment subscribe share follow try keep let get make more one two then
same every next used look above still again until into over under between
сохраните подпишитесь поделитесь напишите какой какая этом меня нам вам это или
почему которые выглядит получилось попробуй напиши нажми видишь
""".split())


def read(path, limit=256_000):
    if path.is_symlink() or not path.is_file() or path.suffix.lower() not in (".txt", ".json"):
        raise ValueError("Choose a regular .txt or .json file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Input exceeds {limit} bytes")
    return raw.decode("utf-8-sig")


def document(path, limit=2_000_000):
    if path.suffix.lower() != ".json":
        raise ValueError("Expected a JSON file")

    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Remove duplicate JSON fields")
        return result

    obj = json.loads(read(path, limit), object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def checked(text, limit, field, multiline=False):
    if (not isinstance(text, str) or len(text) > limit
            or not any(unicodedata.category(c)[0] in "LNPS" for c in text)
            or any(not c.isprintable() and c not in ("\u200d", "\xa0")
                   and not (multiline and c == "\n") for c in text)):
        raise ValueError(f"Expected 1–{limit} printable characters for {field}")
    return text.strip()


def rows(value, field, limit):
    if not isinstance(value, list) or not 1 <= len(value) <= limit or not all(isinstance(v, dict) for v in value):
        raise ValueError(f"Expected 1–{limit} objects for {field}")
    return value


def lines(raw):
    result = []
    for line in raw:
        if isinstance(line, str) and not line.strip():
            continue
        text = checked(line, 2000, "source line", True)
        if not result or text != result[-1]:
            result.append(text)
    if not 1 <= len(result) <= 500 or sum(map(len, result)) > 32000:
        raise ValueError("Supply 1–500 spoken lines, up to 32000 characters in total")
    return result


def edit(path):
    doc = document(path, 16_000_000)
    fps = doc.get("fps", 30)
    if doc.get("version") != 2 or type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError("Choose a Reel Studio v2 project with a supported fps")
    states = clean_states(doc)
    captions = []
    end = 0
    for i, clip in enumerate(rows(doc.get("clips"), "clips", 20000)):
        if "at" not in clip or "duration" not in clip:
            raise ValueError("Each clip needs a start and duration")
        at, duration = snap_clip(dict(clip, id=i), fps)
        end = max(end, at + duration)
        if clip.get("kind") != "text" or clip.get("caption") is not True:
            continue
        track = integer(clip.get("track"), 0, 31, "track")
        if states.get(str(track), {}).get("hidden"):
            continue
        keys = clip.get("keyframes", [])
        if keys != []:
            rows(keys, "keyframes", 2048)
        opacity = [k["opacity"] for k in keys if "opacity" in k] or [clip.get("opacity", 1)]
        if max(number(o, 0, 1, "opacity") for o in opacity) > 0:
            text = checked(clip.get("text"), 2000, "caption", True)
            captions.append((at, track, i, " ".join(text.split())))
    spoken = [row[-1] for row in sorted(captions)]
    return {"seconds": round(end, 3), "caption_count": len(spoken)}, spoken


def sources(args):
    if args.plan:
        if args.project or args.script:
            raise ValueError("Use --plan alone")
        plan = document(args.plan)
        days = rows(plan.get("days"), "days", 31)
        data = [Source(lines(checked(day.get("caption"), 5000, "caption", True).splitlines()),
                       plan.get("product"), day.get("cta")) for day in days]
        return data, plan.get("language"), None, "plan"
    if len(args.script) > (1 if args.project else 31):
        raise ValueError("Use up to 31 scripts, or one script with a project")
    info, captions = edit(args.project) if args.project else (None, [])
    if not args.script:
        if not captions:
            raise ValueError("Supply --script, --plan or a --project with visible caption clips")
        return [Source(lines(captions))], None, info, "captions"
    data, lang = [], None
    for path in args.script:
        if path.suffix.lower() == ".txt":
            data.append(Source(lines(read(path).splitlines())))
        else:
            doc = document(path)
            if lang and doc.get("language", lang) != lang:
                raise ValueError("Group scripts by language")
            lang = doc.get("language", lang)
            spoken = lines(shot.get("spoken") for shot in rows(doc.get("shots"), "shots", 500))
            data.append(Source(spoken, doc.get("keyword"), doc.get("cta")))
    if info is not None:
        def normal(seq):
            return re.findall(r"\w+", " ".join(seq).casefold())
        info["matches_script"] = bool(captions) and normal(captions) == normal(data[0].lines)
    return data, lang, info, "script"


def fields(obj, allowed):
    if not isinstance(obj, dict) or set(obj).difference(allowed):
        raise ValueError("Unexpected copy field or object type. See references/publish_kit.md")


def pool(values, tags=False):
    field = "hashtags" if tags else "keywords"
    low, high = (3, 30) if tags else (1, 10)
    if not isinstance(values, list) or not low <= len(values) <= high:
        raise ValueError(f"Expected {low}–{high} {field}")
    items = [checked(s, 40 if tags else 80, field) for s in values]
    if len({line_key(s) for s in items}) != len(items):
        raise ValueError(f"Duplicate {field}")
    for item in items:
        if re.search("[#＃]", item) or not any(c.isalpha() for c in item) or (tags and not re.fullmatch(r"\w+", item)):
            raise ValueError(f"Use plain {field} without # and keep each hashtag a single word")
    return items


def terms(source, topic):
    # Prefer the opening, repeated subjects and words following articles.
    scores = Counter()
    for i, line in enumerate(source):
        tokens = re.findall(r"[^\W\d_][^\W_]*", line_key(line))
        for j, word in enumerate(tokens):
            if word not in STOP and 3 <= len(word) <= 40:
                article = j and tokens[j-1] in ("the", "a", "an")
                scores[word] += 1 + 4*(i == 0) + 3*article + (j < 2)
    words = [w for w, _ in scores.most_common(12)]
    # Reuse a screenplay's chosen search phrase only if it occurs in the selected speech.
    if (isinstance(topic, str) and 1 <= len(topic) <= 80 and topic.isprintable()
            and not re.search("[#＃]", topic) and contains_phrase(" ".join(source), topic)):
        tag = re.sub(r"\W+", "", line_key(topic))
        if 1 <= len(tag) <= 40 and any(c.isalpha() for c in tag):
            words = [tag] + [w for w in words if w != tag]
            return [topic] + words[1:5], words
    return words[:5], words


def campaign(phase, market, cta_keyword, approved_geotag, tag_count):
    if phase is not None and phase not in PHASES:
        raise ValueError("Choose prelaunch, launch or evergreen for phase")
    if market is not None:
        market = checked(market, 80, "market")
    if cta_keyword is not None:
        cta_keyword = checked(cta_keyword, 40, "cta_keyword")
        if not re.fullmatch(r"\w+", cta_keyword) or not any(c.isalpha() for c in cta_keyword):
            raise ValueError("Use one CTA keyword with at least one letter and no #")
    if approved_geotag is not None:
        approved_geotag = checked(approved_geotag, 100, "approved geotag")
    integer(tag_count, 3, 5, "tag_count")
    return dict(phase=phase, market=market, cta_keyword=cta_keyword,
                approved_geotag=approved_geotag, tag_count=tag_count)


def validate_caption(platform, title, caption):
    if platform == "instagram" and len(caption) > 2200:
        raise ValueError("Shorten Instagram copy to 2200 characters including tags")
    if platform == "tiktok" and len(caption.encode("utf-16-le")) > 4400:
        raise ValueError("Shorten TikTok copy to 2200 UTF-16 units including tags")
    if platform == "youtube" and (len(caption.encode()) > 5000 or re.search("[<>]", title + caption)):
        raise ValueError("Use up to 5000 UTF-8 bytes for YouTube copy and avoid angle brackets")


def opening_match(platform, title, desc, keywords):
    lead = title if platform == "youtube" else desc[:80]
    if platform != "youtube" and len(desc) > 80 and re.match(r"\w\w", desc[79:81]):
        lead = re.sub(r"\w+$", "", lead)
    return bool(keywords and contains_phrase(lead, keywords[0]))


def drafts(index, script, copy, args, slot, language, frequency, defaults):
    source, closing = copy_lines(script)
    fields(copy, {*PLATFORMS, *defaults, "keywords", "hashtags", "audience", "goal"})
    notes = {f: checked(copy[f], 160, f) for f in ("audience", "goal") if f in copy}
    meta = campaign(**{key: copy.get(key, value) for key, value in defaults.items()})
    geotag = meta.pop("approved_geotag")
    tag_count = meta.pop("tag_count")
    keywords, words = terms(source, script.topic)
    base = pool(copy["keywords"]) if "keywords" in copy else keywords
    tags = pool(copy["hashtags"], True) if "hashtags" in copy else words
    hook = " ".join(source[0].split())
    if len(hook) > 100:
        hook = (hook[:99].rsplit(" ", 1)[0] or hook[:99]) + "…"
    automatic = descriptions(source, closing, language, meta["cta_keyword"], frequency)
    for offset, platform in enumerate(PLATFORMS):
        custom = copy.get(platform, {})
        fields(custom, {"description", "keywords", "hashtags", "tag_count"}
               | ({"title"} if platform == "youtube" else set()))
        title = checked(custom.get("title", hook), 100, "title")
        desc = checked(custom.get("description", automatic[platform]), 5000, "description", True)
        if re.search(r"[#＃]\w", desc + " " + title):
            raise ValueError("Keep inline hashtags out of copy and use the hashtags array")
        keywords = pool(custom["keywords"]) if "keywords" in custom else base[:(5, 3, 5)[offset]]
        choices = pool(custom["hashtags"], True) if "hashtags" in custom else tags
        count = custom.get("tag_count", tag_count)
        integer(count, 3, 5, "tag_count")
        supplied = "hashtags" in copy or "hashtags" in custom
        if supplied and len(choices) < count:
            raise ValueError(f"Supply at least {count} hashtags for {platform} or reduce tag_count")
        anchor = [] if supplied else choices[:1]
        rest = choices[len(anchor):]
        start = (args.rotation + index + offset) % max(1, len(rest))
        rotated = ["#" + t for t in (anchor + rest[start:] + rest[:start])[:count]]
        caption = desc + ("\n\n" + " ".join(rotated) if rotated else "")
        validate_caption(platform, title, caption)
        ident = f"{index+1:02d}-{platform}"
        yield dict(id=ident, platform=platform, title=title, description=desc, keywords=keywords,
                   hashtags=rotated, caption=caption, file=ident + ".txt", slot=slot,
                   geotag=geotag if platform == "instagram" else None, tag_count=count,
                   primary_in_opening=opening_match(platform, title, desc, keywords),
                   custom_description="description" in custom, **meta, **notes)


def markdown(kit):
    ru = kit["language"] == "ru"
    out = ["# Черновики публикаций" if ru else "# Publication drafts", "",
           ("Ничего не опубликовано и не запланировано. Проверьте первый кадр, ключевые слова в речи "
            "и на экране, субтитры, факты, один призыв к действию и разрешение на запуск."
            if ru else "Nothing posted or scheduled. Check the first frame, spoken and on-screen search terms, "
            "captions, facts, one call to action and launch approval."), ""]
    info = kit["edit"]
    if info:
        out += [(f"Таймлайн · {info['seconds']} с · Субтитры · {info['caption_count']}"
                 if ru else f"Timeline · {info['seconds']} s · Caption cues · {info['caption_count']}"),
                ("Сверьте с финальным экспортом. Субтитры могут быть неполными."
                 if ru else "Check the final export. Timeline captions may be incomplete."), ""]
        if info.get("matches_script") is False:
            out += [("**Речь в сценарии и субтитры расходятся.**" if ru else
                     "**The script and timeline captions differ.**"), ""]
    for post in kit["posts"]:
        out += [f"## {post['id'][:2]} · {PLATFORMS[post['platform']]}", ""]
        if post["slot"]:
            s = post["slot"]
            out += [f"{s['local']} · {s['timezone']} · {s['utc']}", ""]
        if not post["primary_in_opening"]:
            out += ["Проверьте ключевую фразу в начале." if ru else "Review the opening search phrase.", ""]
        if len(post["hashtags"]) < post["tag_count"]:
            out += ["Добавьте тематические теги." if ru else "Add relevant tags.", ""]
        # Indent all free-form strings as code so user copy cannot embed active Markdown.
        for key, label_ru, label_en in (("audience", "Аудитория", "Audience"), ("goal", "Цель", "Goal"),
                                       ("phase", "Этап", "Phase"), ("market", "Рынок", "Market"),
                                       ("cta_keyword", "Слово для комментария", "Comment keyword"),
                                       ("keywords", "Поиск", "Search terms"), ("geotag", "Геометка", "Location"),
                                       ("title", "Заголовок", "Title"), ("caption", "Подпись", "Caption")):
            value = post.get(key)
            if not value or (key == "title" and post["platform"] != "youtube"):
                continue
            if key == "keywords":
                value = " · ".join(value)
            out += [label_ru if ru else label_en, ""]
            out.extend("    " + line for line in value.splitlines())
            out += [""]
        out += [f"`{post['file']}`", ""]
    return "\n".join(out)


def build(args):
    data, lang, info, kind = sources(args)
    language = args.language or lang or ("ru" if re.search("[А-Яа-яЁё]", data[0].lines[0]) else "en")
    if language not in ("ru", "en"):
        raise ValueError("Use en or ru")
    integer(args.rotation, 0, 1_000_000, "rotation")
    defaults = campaign(args.phase, args.market, args.cta_keyword, args.approved_geotag, args.tag_count)
    copy = [{} for _ in data]
    if args.copy:
        obj = document(args.copy)
        fields(obj, {"posts"})
        copy = rows(obj.get("posts"), "posts", 31)
        if len(copy) != len(data):
            raise ValueError("Supply one copy record per source")
    if args.start is not None:
        times = slots(args.start, args.timezone, len(data), args.interval_days if args.interval_days is not None else 1)
        first_day = date.fromisoformat(times[0]["local"][:10])
        if args.not_before is not None and first_day < local_day(args.not_before, "--not-before"):
            raise ValueError("Start precedes --not-before")
    else:
        if any(opt is not None for opt in (args.timezone, args.interval_days, args.not_before)):
            raise ValueError("Calendar options require --start and --timezone")
        times = [None] * len(data)
    frequency = Counter(key for source in data for key in {line_key(line) for line in source.lines})
    posts = [p for i, source in enumerate(data)
             for p in drafts(i, source, copy[i], args, times[i], language, frequency, defaults)]
    kit = dict(status="draft", published=False, language=language, source=kind, edit=info, posts=posts)
    kit["review"] = publication_review(posts, launch_date=args.launch_date)
    assets = {}
    if args.cover:
        if len(data) != 1:
            raise ValueError("Use --cover with exactly one source")
        from cover_select import selection_files
        kit["cover"], assets = selection_files(args.cover)
    files = {p["file"]: p["caption"] for p in posts}
    files["kit.md"] = markdown(kit)
    files["publications.md"] = listing_text(kit)
    files["kit.json"] = json.dumps(kit, ensure_ascii=False, indent=2) + "\n"
    if times[0]:
        files["calendar.ics"] = calendar_text(posts, language)
    output = args.out
    output.mkdir(parents=True, mode=0o700)
    try:
        for name, body in {**files, **assets}.items():
            with (output / name).open("xb") as stream:
                stream.write(body.encode() if isinstance(body, str) else body)
    except Exception:
        shutil.rmtree(output, ignore_errors=True)
        raise
    return {"drafts": len(posts), "calendar": bool(times[0]), "published": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True, help="New private folder")
    parser.add_argument("--script", action="append", type=Path, default=[], help="Spoken .txt or screenplay .json, repeatable")
    parser.add_argument("--project", type=Path, help="v2 project to read captions or compare with one script")
    parser.add_argument("--plan", type=Path, help="Use days from content_plan.py instead of scripts or project")
    parser.add_argument("--copy", type=Path, help="Original platform copy and keywords JSON")
    parser.add_argument("--cover", type=Path, help="Selected cover directory from cover_select.py for one source")
    parser.add_argument("--language", choices=["ru", "en"])
    parser.add_argument("--phase", choices=PHASES, help="Campaign phase for review and launch checks")
    parser.add_argument("--market", help="Target market for private review")
    parser.add_argument("--cta-keyword", help="One comment keyword for generated copy and custom copy review")
    parser.add_argument("--tag-count", type=int, default=3, choices=(3, 4, 5), help="Target hashtag count per draft")
    parser.add_argument("--approved-geotag", help="Explicitly approved Instagram location for all drafts")
    parser.add_argument("--rotation", type=int, default=0, help="Starting hashtag offset")
    parser.add_argument("--start", help="First tentative local slot YYYY-MM-DDTHH:MM")
    parser.add_argument("--timezone", help="IANA zone such as Europe/London")
    parser.add_argument("--interval-days", type=int)
    parser.add_argument("--not-before", help="Earliest permitted local day YYYY-MM-DD")
    parser.add_argument("--launch-date", help="Local launch day YYYY-MM-DD to check proposed slots")
    args = parser.parse_args()
    try:
        result = build(args)
    except FileExistsError:
        parser.error("Choose a new --out folder")
    except (ValueError, OSError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
