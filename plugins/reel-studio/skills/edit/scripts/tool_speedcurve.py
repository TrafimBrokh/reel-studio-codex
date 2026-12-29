"""Editable per-clip speed curves backed by Studio's private media library."""
import math
import secrets
import tempfile
from pathlib import Path

from project import number
from ramp import Curve, render
from tool_audiofx import store


def video(session, path):
    item = session.assets.get(path) if isinstance(path, str) else None
    if not item or item["kind"] != "video":
        raise ValueError("Исходное видео недоступно в медиатеке")
    entry = session.files[item["src"]]
    file = getattr(entry, "src", entry)
    if file.resolve(strict=True) != file or (session.root/path).resolve(strict=True) != file:
        raise ValueError("Видео изменилось. Откройте проект заново.")
    return file


def slice_curve(curve, left, right, speed):
    """Retain the visible source interval after trimming or splitting a proxy."""
    start, end = curve.source(left), curve.source(right)
    if end-start < 1e-8:
        raise ValueError("Выделен только стоп-кадр. Измените кривую до обрезки.")
    keys = []
    for i, ((t, rate), hold) in enumerate(zip(curve.keys, curve.holds)):
        if start+1e-9 < t < end-1e-9 or abs(t-start) <= 1e-9 or abs(t-end) <= 1e-9:
            t = start if abs(t-start) <= 1e-9 else end if abs(t-end) <= 1e-9 else t
            hold = max(0, min(curve.ends[i], right)-max(curve.ends[i]-hold, left))
            keys.append([t-start, rate*speed, hold/speed])
        if i < len(curve.slopes):
            for boundary in (start, end):
                if t+1e-9 < boundary < curve.keys[i+1][0]-1e-9:
                    keys.append([boundary-start, (rate+curve.slopes[i]*(boundary-t))*speed, 0])
    if len(keys) > 64 or any(not .25 <= rate <= 20 or hold > 3600 for _, rate, hold in keys):
        raise ValueError("Верните прежнюю скорость и границы клипа перед правкой кривой.")
    return start, end-start, keys


def selection(session, clip):
    path = clip["path"]
    video(session, path)
    state = clip.get("speedCurve")
    if "speedCurve" in clip and (not isinstance(state, dict) or state.get("rendered") != path):
        raise ValueError("Видео заменено. Сначала отмените обработку поверх кривой.")
    source = state.get("source") if state else path
    video(session, source)
    timing = state.get("timing") if state else {
        k: clip[k] for k in ("duration", "offset", "speed") if k in clip}
    if not isinstance(timing, dict) or set(timing)-{"duration", "offset", "speed"}:
        raise ValueError("Проверьте границы исходного клипа")
    offset = number(timing.get("offset", 0), 0, 86400, "offset")
    rate = number(timing.get("speed", 1), .25, 4, "speed")
    length = min(number(timing.get("duration"), 1e-8, 86400, "duration") * rate,
                 session.assets[source]["duration"] - offset)
    curve = Curve(state.get("points") if state else [[0, rate, 0]], length)
    if state:
        left, speed = clip.get("offset", 0), clip.get("speed", 1)
        media_length = session.assets[path]["duration"]
        right = left + clip["duration"]*speed
        if left > 1e-7 or right < media_length-1e-6 or speed != 1:
            if right >= media_length-1e-6:
                right = curve.ends[-1]
            start, length, points = slice_curve(curve, left, right, speed)
            offset += start
            timing = dict(offset=offset, duration=length/rate, speed=rate)
            curve = Curve(points, length)
    return source, timing, offset, length, curve


def resize(clip, duration):
    ratio = duration/clip["duration"]
    updated = dict(clip, duration=duration)
    if "keyframes" in clip:
        updated["keyframes"] = [dict(k, t=min(duration, k["t"]*ratio)) for k in clip["keyframes"]]
    for key in ("fadeIn", "fadeOut"):
        if key in clip:
            updated[key] = clip[key]*ratio
    return updated


def stamp(file):
    stat = file.stat()
    return file, stat.st_mtime_ns, stat.st_size


def materialize(session, source, curve, offset, length, fps, preview):
    file = video(session, source)
    if session.assets[source].get("alpha"):
        raise ValueError("Для кривой нужно видео без прозрачности")
    cache = getattr(session, "_speed_curve_renders", {})
    settings = offset, length, fps, tuple(map(tuple, curve.points))
    key = stamp(file), settings
    if key in cache:
        saved, proxy, saved_stamp, proxy_stamp = cache[key]
        if stamp(video(session, saved)) == saved_stamp and stamp(video(session, proxy)) == proxy_stamp:
            return session.assets[proxy]["src"] if preview else (saved, proxy)
    # Keep one temporary preview. Applying the same settings promotes its
    # exact bytes to the project library without running the encoder twice.
    previous = getattr(session, "_speed_curve_preview", None)
    with tempfile.TemporaryDirectory(dir=session.cache if preview else session.storage) as folder:
        if previous and previous[0] == key and previous[1].is_file() and stamp(previous[1]) == previous[3]:
            out = previous[1]
            if preview:
                return previous[2]
        else:
            out = Path(folder)/"curve.mp4"
            render(file, curve.points, out, fps, offset=offset, length=length)
            if preview:
                path = session.cache/("speed-" + secrets.token_hex(12) + ".mp4")
                out.rename(path)
                src = session.serve(path)
                session._speed_curve_preview = key, path, src, stamp(path)
                if previous:
                    session.files.pop(previous[2], None)
                    previous[1].unlink(missing_ok=True)
                return src
        # Studio reloads only referenced paths and explicit imports. Save a private
        # source copy when replacing the last direct link to external footage.
        if file.parent != session.storage:
            source = store(session, file, "speed-source-")
        proxy = store(session, out, "speed-curve-")
    saved_stamp = stamp(video(session, source))
    cache[key] = cache[saved_stamp, settings] = source, proxy, saved_stamp, stamp(video(session, proxy))
    while len(cache) > 64:
        cache.pop(next(iter(cache)))
    session._speed_curve_renders = cache
    return source, proxy


def handle(session, data):
    if set(data)-{"project", "id", "action", "points", "target", "position"}:
        raise ValueError("Неизвестный параметр кривой")
    project, action = data["project"], data.get("action")
    clip = next((c for c in project["clips"] if c["id"] == data.get("id")), None)
    if not clip or clip["kind"] != "video":
        raise ValueError("Выберите видео на таймлайне")
    source, timing, offset, length, curve = selection(session, clip)
    state = clip.get("speedCurve", {})
    original = state.get("original", clip["path"])
    if not isinstance(original, str):
        raise ValueError("Проверьте исходное видео")
    fps = project.get("fps", 30)
    if action == "controls":
        pos = number(data.get("position", clip["at"]), 0, 172800, "position")
        delta = pos-clip["at"]
        cursor = curve.source(delta) if 0 <= delta < clip["duration"] else 0
        return dict(points=curve.points, length=length, offset=offset, cursor=cursor,
                    src=session.assets[source]["src"], active=bool(state))
    if action == "reset":
        if not state:
            return {"project": project}
        restored = original if original in session.assets else source
        video(session, restored)
        updated = resize(clip, timing["duration"])
        for field in ("speedCurve", "speed", "offset"):
            updated.pop(field, None)
        updated.update(timing, path=restored)
    elif action in ("fit", "preview", "apply"):
        if not isinstance(data.get("points"), list):
            raise ValueError("Задайте точки кривой")
        target = None
        if action == "fit" or "target" in data:
            target = number(data.get("target"), 1/fps, 86400, "duration")
        try:
            curve = Curve(data["points"], length, target)
        except ValueError as exc:
            if target is not None:
                raise ValueError("Невозможно уложиться в это время при скорости 0,25–20× и выбранных паузах.") from exc
            raise ValueError("Проверьте время, скорость и удержание точек.") from exc
        duration = max(1, math.floor(curve.ends[-1]*fps+.5+1e-9))/fps
        if duration > 86400:
            raise ValueError("Длина результата превышает 24 часа")
        if action == "fit":
            return dict(points=curve.points, duration=duration)
        media = materialize(session, source, curve, offset, length, fps, action == "preview")
        if action == "preview":
            return dict(src=media, duration=duration, points=curve.points)
        source, proxy = media
        updated = resize(clip, duration)
        updated.update(path=proxy, offset=0, speed=1,
                       speedCurve=dict(source=source, original=original, timing=timing,
                                       points=curve.points, rendered=proxy, fps=fps))
    else:
        raise ValueError("Неизвестное действие с кривой")
    result = dict(project, clips=[updated if c is clip else c for c in project["clips"]])
    session.check(result)
    return {"project": result}
