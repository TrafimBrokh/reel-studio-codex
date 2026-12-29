"""Plan editable title and logo animation from short Russian or English requests."""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import secrets

from project import frames, integer, media_info, number, snap_clip, string, validate


QUOTED = re.compile(r'''«([^»]*)»|“([^”]*)”|"([^"]*)"|(?<!\w)'([^']*)'(?!\w)''')
GROUP = re.compile(r"(motion-[a-f0-9]{16})-(text|image)")
NUM = r"([+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+))"
UNIT = r"(?:секунд[ыуае]?|сек|с|seconds?|secs?|s)"
MOVES = {
    "слева": r"слева|from (?:the )?left|slide right|вправо",
    "справа": r"справа|from (?:the )?right|slide left|влево",
    "сверху": r"сверху|from (?:the )?(?:top|above)|slide down|вниз",
    "снизу": r"снизу|from (?:the )?(?:bottom|below)|slide up|вверх",
    "проявление": r"прояв\w*|плавно|fade(?: in)?",
    "пружина": r"пружин\w*|подскок\w*|отскок\w*|pop|bounce|zoom in",
    "поворот": r"вращ\w*|поворот\w*|spin|rotate",
    "без движения": r"без (?:анимации|движения)|статич\w*|static|no (?:animation|motion)",
}
COLORS = {
    "#FFFFFF": r"white|бел\w*", "#000000": r"black|черн\w*",
    "#FF0000": r"red|красн\w*", "#0000FF": r"blue|син(?:ий|яя|его|им|ей|юю|ее|ие)",
    "#00FF00": r"green|зелен\w*", "#FFFF00": r"yellow|желт\w*",
    "#FFA500": r"orange|оранжев\w*", "#FF69B4": r"pink|розов\w*",
    "#800080": r"purple|фиолетов\w*", "#00FFFF": r"cyan|голуб\w*",
}


def _match(pattern, words):
    return re.search(r"\b(?:" + pattern + r")\b", words)


def _decimal(value):
    return float(value.replace(",", "."))


def parse(prompt):
    """Treat quoted copy as literal text, even when it contains command words."""
    prompt = string(prompt, 1200, "prompt")
    quotes = list(QUOTED.finditer(prompt))
    words = " ".join(QUOTED.sub(" ", prompt).lower().replace("ё", "е").split())
    if len(quotes) > 1 or any(c in words for c in '«»“”"'):
        raise ValueError("Заключите один новый текст в кавычки «…».")
    if _match(r"удали\w*|убери|delete|remove|execute|jsx|javascript|https?|выполни\w*", words):
        raise ValueError("Здесь доступны только создание и правка анимации.")
    change = {}
    if quotes:
        change["text"] = string(next(s for s in quotes[0].groups() if s is not None).strip(), 1000, "text")
    tint = re.search(r"#[\da-f]{6}\b", words)
    if "#" in words and not tint:
        raise ValueError("Укажите цвет в формате #RRGGBB.")
    if tint:
        change["color"] = tint[0].upper()
    else:
        for color, pattern in COLORS.items():
            if _match(pattern, words):
                change["color"] = color
                break
    size = _match(r"(?:размер(?: шрифта)?|шрифт|font(?: size)?|size)\s*[:=]?\s*(\d+)\s*(?:px|пкс)?", words)
    if size:
        change["fontSize"] = integer(int(size[1]), 1, 1200, "fontSize")
    for name, pattern in MOVES.items():
        if _match(pattern, words):
            change["move"] = name
            break
    if re.search(r"\d\s*:\s*\d", words):
        raise ValueError("Укажите время в секундах.")
    words = re.sub(r"\bна секунду (позже|раньше)\b", r"1 с \1", words)
    words = re.sub(r"\ba second (later|earlier)\b", r"1 s \1", words)
    relative = _match(r"(?:на |by )?" + NUM + r"\s*" + UNIT + r"\s*(позже|раньше|later|earlier)", words)
    if relative:
        change["shift"] = _decimal(relative[1]) * (-1 if relative[2] in ("раньше", "earlier") else 1)
        words = words[:relative.start()] + " " + words[relative.end():]
    else:
        relative = _match(r"(?:сдвинь на|shift by) " + NUM + r"\s*" + UNIT, words)
        if relative:
            change["shift"] = _decimal(relative[1])
            words = words[:relative.start()] + " " + words[relative.end():]
    at = _match(r"на " + NUM + r"(?:(?:-?(?:й|ой))?\s+секунде|-?(?:ю|ую)\s+секунду)", words)
    if at:
        change["at"] = _decimal(at[1])
        words = words[:at.start()] + " " + words[at.end():]
    words = re.sub(r"\b(?:перенеси|появление|старт) на (?=\d)", "старт ", words)
    for field, pattern in (
        ("at", r"начало|старт|начни|появление|с|в|at|start|move to"),
        ("duration", r"на|длительность|длительностью|длиной|for|duration|lasting"),
        ("entrance", r"за|over"),
    ):
        match = _match(r"(?:" + pattern + r")\s*[:=]?\s*" + NUM + r"\s*" + UNIT + r"?", words)
        if match:
            change[field] = number(_decimal(match[1]), 0, 86400, field)
    if "entrance" in change and not change["entrance"]:
        raise ValueError("Увеличьте время появления или укажите «без движения».")
    if "shift" in change and "at" in change:
        raise ValueError("Укажите начало или сдвиг по времени.")
    if _match(r"быстрее|faster", words):
        change["pace"] = .65
    elif _match(r"медленнее|slower", words):
        change["pace"] = 1.5
    change["logo"] = bool(_match(r"лого(?:тип\w*)?|logo", words))
    change["new"] = bool(_match(r"создай|добавь|новую анимацию|create|add|new (?:animation|title)", words))
    change["animate"] = bool(_match(r"анимир\w*|animate", words))
    return change


def _logo(images, choice, selected):
    if choice is not None:
        if not isinstance(choice, str) or choice not in images:
            raise ValueError("Выберите изображение из Медиа.")
        return choice
    if selected and selected["kind"] == "image" and selected["path"] in images:
        return selected["path"]
    if len(images) == 1:
        return next(iter(images))
    raise ValueError("Импортируйте изображение и выберите его в «Графика из чата».")


def _track(project, locked, at, duration):
    top = max((c["track"] for c in project["clips"] if c["at"] < at + duration - 1e-8
               and c["at"] + c["duration"] > at + 1e-8), default=-1)
    for i in range(top + 1, 32):
        row = project.get("trackSettings", {}).get(str(i), {})
        if i not in locked and not row.get("hidden") and not row.get("solo"):
            return i
    raise ValueError("Нет свободной верхней дорожки.")


def _create(project, data, change, locked, logo):
    span = data.get("range") or {}
    start = change.get("at", span.get("start", data.get("position", 0)))
    duration = change.get("duration", span["end"] - span["start"] if span else 3)
    at, duration = snap_clip(dict(id="motion", at=start, duration=duration), project.get("fps", 30))
    group = "motion-" + secrets.token_hex(8)
    clips = []
    for kind in ("image", "text"):
        if (kind == "image" and not logo) or (kind == "text" and "text" not in change):
            continue
        c = dict(id=group+"-"+kind, kind=kind, at=at, duration=duration, x=.5,
                 track=_track(project, locked, at, duration))
        if kind == "image":
            c.update(path=logo, fit="contain", scale=.27, y=.41 if "text" in change else .5)
        else:
            size = round(min(.067*project.get("width", 1080), .09*project.get("height", 1920)))
            c.update(fontSize=size, color="#FFFFFF", y=.65 if logo else .5)
        project["clips"].append(c)
        clips.append(c)
    if not clips:
        raise ValueError("Добавьте текст в кавычках или укажите логотип.")
    return clips


def _pair(project, target):
    # A split or duplicate gets a fresh clip ID and does not inherit the link.
    matched = GROUP.fullmatch(target["id"])
    if not matched or matched[2] != target["kind"]:
        return [target]
    return [c for c in project["clips"] if c["kind"] in ("text", "image")
            and c["id"] == matched[1] + "-" + c["kind"]]


def _entrance(clip, move, seconds, fps):
    # Replace transform channels only. Preserve e.g. hand-keyed colour corrections.
    axes = {"x", "y", "scale", "rotation", "opacity"}
    points = {}
    for key in clip.get("keyframes", []):
        remain = {k: v for k, v in key.items() if k not in axes}
        if len(remain) > 1:
            points.setdefault(key["t"], {}).update(remain)
    clip["fadeIn"] = 0
    if move != "без движения":
        count = min(round(clip["duration"] * fps) - 1, max(1, round(seconds * fps)))
        if count < 1:
            raise ValueError("Для движения нужно хотя бы два кадра.")
        for frame in sorted({0, round(count*.4), round(count*.7), count}):
            t = frame / fps
            u = frame / count
            distance = (1-u)**3
            k = points.setdefault(t, dict(t=t))
            k["opacity"] = clip.get("opacity", 1) * min(1, u*1.7)
            if move in ("слева", "справа"):
                k["x"] = clip.get("x", .5) + distance * (-.36 if move == "слева" else .36)
            elif move in ("сверху", "снизу"):
                k["y"] = clip.get("y", .5) + distance * (-.25 if move == "сверху" else .25)
            elif move == "пружина":
                k["scale"] = max(.05, min(5, clip.get("scale", 1) * (.55 if not frame else 1.09 if u < .85 else 1)))
            elif move == "поворот":
                k["rotation"] = clip.get("rotation", 0) - 90 * distance
    clip["keyframes"] = [points[t] for t in sorted(points)]


def _revise(clip, change, fps):
    old = clip["duration"]
    start = change.get("at", clip["at"]) + change.get("shift", 0)
    if any(field in change for field in ("at", "shift", "duration")):
        clip["at"], clip["duration"] = snap_clip(dict(id=clip["id"], at=start,
            duration=change.get("duration", old)), fps)
    if clip["kind"] == "text":
        clip.update({k: change[k] for k in ("text", "color", "fontSize") if k in change})
    if old != clip["duration"]:
        ratio = clip["duration"]/old
        for key in clip.get("keyframes", []):
            key["t"] = min(clip["duration"], key["t"]*ratio)
        for k in ("fadeIn", "fadeOut"):
            if k in clip:
                clip[k] *= ratio
    if "move" in change:
        _entrance(clip, change["move"], change.get("entrance", .5)*change.get("pace", 1), fps)
    elif "pace" in change or "entrance" in change:
        keys = [k for k in clip.get("keyframes", []) if {"x","y","scale","rotation","opacity"}.intersection(k)]
        last = max((k["t"] for k in keys), default=0)
        if not last:
            raise ValueError("Сначала задайте движение, например «слева».")
        end = min(clip["duration"] - 1/fps, frames(change.get("entrance", last)*change.get("pace", 1), fps))
        if end <= 0:
            raise ValueError("Увеличьте время появления.")
        # If a correction and a transform share a keyframe, keep the correction in place.
        for k in keys:
            extra = {name: k.pop(name) for name in list(k)
                     if name not in ("x", "y", "rotation", "opacity", "scale", "t")}
            if extra:
                clip["keyframes"].append(dict(t=k["t"], **extra))
            k["t"] = frames(k["t"]*end/last, fps)
        clip["keyframes"].sort(key=lambda k: k["t"])


def plan(data, images):
    project = copy.deepcopy(data["project"])
    fps = project.get("fps", 30)
    locked = {integer(i, 0, 31, "track") for i in data.get("locked", [])}
    change = parse(data["prompt"])
    target = next((c for c in project["clips"] if c["id"] == data.get("selected")), None)
    editable = target and target["kind"] in ("text", "image")
    create = change["new"] or not editable or (change["animate"] and "text" in change)
    if not editable and _match(r"замени|измени|поменяй|change|replace", QUOTED.sub("", data["prompt"]).lower()):
        raise ValueError("Для правки выберите слой текста или графики.")
    # A follow-up can add a caption to a logo created in a previous turn.
    link = GROUP.fullmatch(target["id"]) if editable else None
    attach_title = (link and link[2] == target["kind"] == "image" and "text" in change
                    and not change["logo"] and not data.get("logo") and len(_pair(project, target)) == 1)
    if attach_title:
        create = False
        caption = dict(id=link[1]+"-text", kind="text", y=.65, x=.5, duration=target["duration"],
                       at=target["at"], track=_track(project, locked, target["at"], target["duration"]),
                       fontSize=round(min(.067*project.get("width", 1080), .09*project.get("height", 1920))))
        project["clips"].append(caption)
        if target.get("y") == .5:
            target["y"] = .41
            for key in target.get("keyframes", []):
                if "y" in key:
                    key["y"] -= .09
        if "move" not in change:
            _entrance(caption, "снизу", .5, fps)
    if create:
        logo = _logo(images, data.get("logo"), target) if change["logo"] or data.get("logo") else None
        clips = _create(project, data, change, locked, logo)
        change.setdefault("move", "снизу")
    else:
        clips = _pair(project, target)
        if change["logo"] and not any(c["kind"] == "image" for c in clips):
            raise ValueError("Для новой анимации напишите «добавь логотип» и текст в кавычках.")
        if change["animate"] and "move" not in change:
            change["move"] = "снизу"
    if any(c["track"] in locked for c in clips):
        raise ValueError("Разблокируйте дорожки графики.")
    text = next((c for c in clips if c["kind"] == "text"), None)
    if not text and {"color", "text", "fontSize"}.intersection(change):
        raise ValueError("Для надписи добавьте логотип вместе с текстом в кавычках.")
    for c in clips:
        _revise(c, change, fps)
    if project == data["project"]:
        raise ValueError("Нет изменений. Попробуйте «слева с 2 с на 3 с».")
    active = text or clips[0]
    focus = active["at"] + min(max(0, active["duration"]-1/fps), frames(change.get("entrance", .5), fps))
    lines = [("Добавить" if create else "Изменить") + " графику" +
             (" · " + change["move"] if "move" in change else "")]
    for c in clips:
        name = (f'«{c["text"]}» · {c.get("color", "#FFFFFF")} · {c.get("fontSize", 64)} px'
                if c["kind"] == "text" else Path(c["path"]).name)
        lines.append(f'{name} · {c["at"]:.3f}–{c["at"]+c["duration"]:.3f} с · дорожка {c["track"]+1}')
    if "move" in change and not create:
        lines.append("Заменятся ключевые кадры движения и прозрачности.")
    if "pace" in change:
        lines.append("Появление станет " + ("быстрее." if change["pace"] < 1 else "медленнее."))
    if "entrance" in change:
        lines.append(f'Время появления до {change["entrance"]:g} с.')
    return dict(data=project, active=active["id"], focus=focus, description="\n".join(lines),
                layers=[c["id"] for c in clips])


def handle(session, data):
    images = {key for key, asset in session.assets.items() if asset["kind"] == "image"}
    result = plan(data, images)
    session.check(result["data"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("prompt")
    parser.add_argument("--then", action="append", default=[], help="Follow-up for the selected graphic")
    parser.add_argument("--clip", help="Selected timeline clip ID")
    parser.add_argument("--logo", type=Path, help="Local still image relative to the project")
    parser.add_argument("--out", "-o", type=Path, required=True)
    args = parser.parse_args()
    try:
        src = args.project.expanduser().resolve(strict=True)
        project = json.loads(src.read_bytes())
        validate(project, src.parent, allow_empty=True)
        images = {c["path"] for c in project["clips"] if c["kind"] == "image"}
        data = dict(project=project, selected=args.clip)
        if args.clip is not None and not any(c["id"] == args.clip for c in project["clips"]):
            raise ValueError("Unknown clip ID")
        if args.logo:
            logo = (src.parent / args.logo.expanduser()).resolve(strict=True)
            if media_info(logo)["kind"] != "image":
                raise ValueError("Choose a still image")
            data["logo"] = os.path.relpath(logo, src.parent)
            images.add(data["logo"])
        for prompt in [args.prompt, *args.then]:
            result = plan(dict(data, prompt=prompt), images)
            project = result["data"]
            validate(project, src.parent)
            data = dict(project=project, selected=result["active"])
        out = args.out.expanduser().absolute()
        if out.suffix.lower() != ".json":
            raise ValueError("Choose a new JSON file")
        out.parent.mkdir(parents=True, exist_ok=True)
        for c in project["clips"]:
            if c.get("path"):
                c["path"] = os.path.relpath((src.parent/c["path"]).resolve(), out.parent.resolve())
        with out.open("x", encoding="utf-8") as file:
            json.dump(project, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
        print(result["description"])
        print(out)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
