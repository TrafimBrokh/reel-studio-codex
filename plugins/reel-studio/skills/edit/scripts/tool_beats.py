"""Plan a new layer of muted shots over one existing soundtrack clip."""
from uuid import uuid4

from beat_sections import InstructionError
from beats import analyze, sequence
from project import integer, snap_clip


def registered(session, name):
    item = session.assets.get(name) if isinstance(name, str) else None
    if not item:
        raise ValueError("Сначала импортируйте все файлы в Медиа.")
    original = session.files[item["src"]]
    path = getattr(original, "src", original)
    if path.resolve(strict=True) != path or (session.root/name).resolve(strict=True) != path:
        raise ValueError("Файл изменился. Откройте проект заново.")
    return path, item


def handle(session, data):
    project = data["project"]
    fps = project.get("fps", 30)
    clip = next((c for c in project["clips"] if c["id"] == data["id"]), None)
    if not clip or clip["kind"] != "audio" or clip.get("role") == "voice" or clip.get("speed", 1) != 1:
        raise ValueError("Выберите отдельный аудиоклип без ускорения и без метки речи.")
    audio, info = registered(session, clip["path"])
    at, duration = snap_clip(clip, fps)
    if info["kind"] != "audio" or not .25 <= duration <= 1800:
        raise ValueError("Нужен аудиоклип от 0,25 с до 30 минут.")
    paths = data.get("paths")
    if not isinstance(paths, list) or not paths or len(paths) > 500:
        raise ValueError("Выберите от 1 до 500 видео или изображений.")
    windows = []
    for name in paths:
        _, item = registered(session, name)
        if item["kind"] not in ("image", "video"):
            raise ValueError("Для монтажа нужны видео или фото.")
        end = float("inf") if item["kind"] == "image" else item["duration"]
        windows.append((name, item["kind"], 0, end))
    meter = integer(data.get("meter", 4), 2, 6, "meter")
    locked = {integer(i, 0, 31, "track") for i in data.get("locked", [])}
    try:
        points, report = analyze(audio, clip.get("offset", 0), duration, fps,
                                 meter, data.get("prompt", ""))
    except InstructionError as error:
        raise ValueError("Разделите правила запятыми. Например, «куплет каждые 4 доли, припев каждый бит».") from error
    except ValueError as error:
        raise ValueError("Не удалось разобрать ритм. Выберите трек с более отчётливыми ударами.") from error
    span = points[-1]/fps
    updated = clip
    if span < duration:
        if clip["track"] in locked:
            raise ValueError("Разблокируйте звуковую дорожку для обрезки по акценту.")
        if any(key["t"] > span for key in clip.get("keyframes", [])):
            raise ValueError("За последним акцентом есть ключевые кадры. Перенесите их перед обрезкой.")
        updated = dict(clip, duration=span)

    # Keep captions above the new visuals and all dialogue at its original time.
    overlap = [c for c in project["clips"] if c["at"] < at+span-1e-8 and c["at"]+c["duration"] > at+1e-8]
    floor = max((c["track"] for c in overlap if c["kind"] in ("video", "image")), default=-1)
    ceiling = min((c["track"] for c in overlap if c["kind"] == "text"), default=32)
    used = locked | {c["track"] for c in overlap}
    settings = project.get("trackSettings", {})
    track = next((n for n in range(floor+1, ceiling) if n not in used
                  and not settings.get(str(n), {}).get("hidden")
                  and not settings.get(str(n), {}).get("solo")), None)
    if track is None:
        raise ValueError("Освободите дорожку над видео и под титрами.")
    try:
        shots = sequence(windows, points, fps, "cover", data.get("reuse") is True)
    except ValueError as error:
        raise ValueError("Не хватает материала. Добавьте более длинные клипы или разрешите повторы.") from error
    group = uuid4().hex[:12]
    for shot in shots:
        shot.update(id=group+"-"+shot["id"], track=track, at=round((at+shot["at"])*fps)/fps)
    report.update(at=at, audioId=clip["id"])
    clips = [updated if c is clip else c for c in project["clips"]]
    result = dict(project, clips=clips+shots, beatSync=report)
    session.check(result)
    return dict(project=result, focus=shots[0]["id"], track=track, trimmed=span < duration)
