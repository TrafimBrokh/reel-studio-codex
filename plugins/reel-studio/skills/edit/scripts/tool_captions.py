"""Edit word highlights on the unsaved timeline of the local Studio session."""
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

import karaoke
from mix import mix
from project import frames, integer, media_info
from tracks import bus


def read_sidecar(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024**2:
        raise ValueError("Недоступны данные старых субтитров")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def existing(session, project):
    if not any(c.get("karaoke") for c in project["clips"]):
        return {}
    if isinstance(project.get("karaokeEdit"), dict):
        return project["karaokeEdit"]
    # Only migrate known legacy exports next to the opened project. The browser
    # cannot designate another JSON file through a clip or request path.
    if not any(c.get("karaoke") and re.fullmatch(r"plates/[0-9]+[.]png", c.get("path", ""))
               for c in session.project["clips"]):
        return {}
    settings = session.root/"style.json"
    return dict(words=read_sidecar(session.root/"words.json"),
                style=read_sidecar(settings) if settings.exists() else {})


def timed(words, fps, limit, strict=False):
    """Offer recognition tokens as distinct frame intervals before editing."""
    words = karaoke.read_words(words)
    if strict:
        previous = 0
        for i, word in enumerate(words, 1):
            a, b = [round(frames(word[k], fps)*fps) for k in ("start", "end")]
            if a < previous or not a < b <= limit:
                raise ValueError(f"Слово №{i} · проверьте границы, пересечение и длину в кадрах")
            previous = b
    return [dict(w, start=w["start"]/fps, end=w["end"]/fps)
            for group in karaoke.phrases(words, fps, limit, 8) for w in group]


def recognize(audio, folder, language):
    script = Path(__file__).with_name("transcribe.py").resolve()
    out = folder/"words.json"
    cmd = [sys.executable, "-B", str(script), str(audio), "--words", str(out)]
    if language:
        cmd += ["--language", language]
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1800)
    if result.returncode:
        if b"no timed speech" in result.stderr:
            raise ValueError("Речь не найдена. Проверьте дорожку и язык.")
        raise ValueError("Не удалось распознать речь. Проверьте язык и локальную установку setup-speech.sh.")
    return read_sidecar(out)


def transcribe(session, canvas, track, language):
    if not isinstance(language, str) or not re.fullmatch(r"(?:[a-z]{2,3})?", language):
        raise ValueError("Введите код языка, например ru или en")
    if track is not None:
        integer(track, 0, 31, "track")
    clips = [c for c in bus(canvas)["clips"] if c["kind"] in ("audio", "video")
             and (track is None or c["track"] == track) and media_info(Path(c["path"]))["audio"]]
    with tempfile.TemporaryDirectory(dir=session.cache) as temp:
        audio = Path(temp)/"dialogue.wav"
        if not clips or not mix(dict(canvas, clips=clips), audio):
            raise ValueError("Нет звука. Проверьте выбор дорожки, громкость и режим соло.")
        raw = recognize(audio, Path(temp), language)
    # Whisper can put the first token in the silence before a delayed clip.
    spans = sorted((s["at"], s["at"] + s["duration"])
                   for c in clips for s in karaoke.audible_spans(c))
    words = []
    pos = 0
    for word in karaoke.read_words(raw):
        while pos < len(spans) and spans[pos][1] <= word["start"]:
            pos += 1
        if pos == len(spans):
            break
        left = max(word["start"], spans[pos][0])
        if left <= word["end"]:
            words.append(dict(word, start=left))
    if not words:
        raise ValueError("В выбранных клипах не найдена речь")
    return words


def destination(canvas, old, locked):
    if old & locked:
        raise ValueError("Разблокируйте дорожку с подсветкой")
    taken = {c["track"] for c in canvas["clips"]}
    if len(old) == 1 and not taken & old:
        return next(iter(old))
    top = max((c["track"] for c in canvas["clips"] if c["kind"] != "audio"), default=-1)
    for i in range(top+1, 32):
        settings = canvas.get("trackSettings", {}).get(str(i), {})
        if i not in taken | locked and not settings.get("hidden") and not settings.get("solo"):
            return i
    raise ValueError("Освободите дорожку над видео для субтитров")


def handle(session, data):
    project, action = data["project"], data["action"]
    retained = [c for c in project["clips"] if not c.get("karaoke")]
    if not retained:
        raise ValueError("Сначала добавьте материал на таймлайн")
    canvas = session.check(dict(project, clips=retained))
    fps = canvas["fps"]
    limit = max(round((c["at"]+c["duration"])*fps) for c in canvas["clips"])
    old = {c["track"] for c in project["clips"] if c.get("karaoke")}
    if action == "load":
        saved, words, settings = {}, [], karaoke.style({"hold": False})
        try:
            saved = existing(session, project)
            if saved:
                settings = karaoke.style(saved.get("style", {}))
                words = timed(saved["words"], fps, limit)
        except (ValueError, KeyError, TypeError, OSError):
            pass
        warning = "Старые метки недоступны. Загрузите слова или распознайте речь заново." if old and not words else ""
        return dict(words=words, style=settings, limit=limit, warning=warning)
    if action == "transcribe":
        words = transcribe(session, canvas, data.get("track"), data.get("language", ""))
        return dict(words=timed(words, fps, limit))
    if action == "import":
        return dict(words=timed(data["words"], fps, limit))
    if action != "apply":
        raise ValueError("Неизвестная команда субтитров")
    if old and data.get("replace") is not True:
        raise ValueError("Подтвердите замену существующей подсветки")
    track = destination(canvas, old, {integer(t, 0, 31, "track") for t in data["locked"]})
    words = timed(data["words"], fps, limit, strict=True)
    settings = karaoke.style(data["style"])
    folder = session.storage/("captions-" + secrets.token_hex(12))
    path = karaoke.compose(project, session.root, words, folder, settings=settings,
                           replace=True, preserve_text=True, track=track)
    generated = json.loads(path.read_text(encoding="utf-8"))
    # Reuse the exact registered paths (including any original aliases) for all
    # source media. Only allow the newly generated PNGs into the asset library.
    clips = retained.copy()
    for c in generated["clips"][len(retained):]:
        if not c.get("karaoke") or not re.fullmatch(r"plates/[0-9]+[.]png", c["path"]):
            raise ValueError("Ошибка создания субтитров")
        plate = folder/c["path"]
        if plate.resolve(strict=True).parent != folder/"plates":
            raise ValueError("Проверьте папку субтитров")
        c["path"] = session.relative(plate)
        session.add(c["path"])
        clips.append(c)
    updated = dict(project, clips=clips, karaokeEdit=generated["karaokeEdit"])
    session.check(updated)
    return dict(project=updated)
