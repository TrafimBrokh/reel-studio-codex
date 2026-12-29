"""Edit word highlights on the unsaved timeline of the local Studio session."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

from PIL import ImageFont

import karaoke
from mix import mix
from project import frames, integer, media_info
from tracks import bus


MAX_FONT = 8 * 1024**2


def face_name(raw):
    if not 0 < len(raw) <= MAX_FONT or raw[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise ValueError("Нужен файл TTF или OTF до 8 МБ")
    try:
        face = ImageFont.truetype(io.BytesIO(raw), 24)
        face.getmask("A")
        return " ".join(face.getname())[:100]
    except (OSError, ValueError, UnicodeError) as error:
        raise ValueError("Не удалось открыть этот шрифт") from error


def resolve_font(session, key):
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}[.](?:ttf|otf)", key):
        raise ValueError("Загрузите файл шрифта в этот проект")
    path = session.storage/("caption-font-" + key)
    if (path.is_symlink() or not path.is_file() or path.resolve().parent != session.storage
            or path.stat().st_size > MAX_FONT or hashlib.sha256(path.read_bytes()).hexdigest() != key[:64]):
        raise ValueError("Шрифт не найден или изменён. Выберите шрифт заново.")
    return path


def upload_font(session, name, encoded):
    if (not isinstance(name, str) or not re.fullmatch(r"[^./\\\x00-\x1f][^/\\\x00-\x1f]{0,250}[.](?:ttf|otf)",
                                                     name, re.I)
            or not isinstance(encoded, str) or len(encoded) > 4*((MAX_FONT+2)//3)):
        raise ValueError("Выберите локальный файл TTF или OTF до 8 МБ")
    raw = base64.b64decode(encoded, validate=True)
    label = face_name(raw)
    key = hashlib.sha256(raw).hexdigest()+Path(name).suffix.lower()
    # Do not use the submitted name as a path or register the font for serving.
    path = session.storage/("caption-font-" + key)
    if not path.exists():
        with path.open("xb") as file:
            file.write(raw)
    resolve_font(session, key)
    return dict(key=key, label=label)


def preview(canvas, settings, words, index, limit, font):
    fps = canvas["fps"]
    target = round(words[integer(index, 0, len(words)-1, "word")]["start"]*fps)
    if font is None:
        font = next((p for p in karaoke.FONTS if Path(p).is_file()), None)
        if not font:
            raise ValueError("Загрузите файл шрифта")
    for group in karaoke.phrases(words, fps, limit, settings["group"]):
        if not group[0]["start"] <= target < group[-1]["end"]:
            continue
        selected = karaoke.accents(group, settings, karaoke.vocabulary(words), fps)
        selected.update({i:"manual" for i,w in enumerate(group) if w.get("accent")})
        for img, a, b in karaoke.plates(group, settings, font, canvas["width"], canvas["height"], selected, fps):
            if a <= target < b:
                buf = io.BytesIO()
                img.thumbnail((900, 400))
                img.save(buf, format="PNG")
                return dict(png=base64.b64encode(buf.getvalue()).decode("ascii"))
    raise ValueError("Выберите слово для просмотра")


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
        font = None
        if saved.get("font"):
            try:
                path = resolve_font(session, saved["font"])
                font = dict(key=saved["font"], label=face_name(path.read_bytes()))
            except (ValueError, OSError):
                warning += " Шрифт проекта недоступен. Выберите шрифт заново или используйте стандартный."
        return dict(words=words, style=settings, limit=limit, warning=warning, font=font)
    if action == "font":
        return upload_font(session, data["name"], data["encoded"])
    if action == "transcribe":
        words = transcribe(session, canvas, data.get("track"), data.get("language", ""))
        return dict(words=timed(words, fps, limit))
    if action == "import":
        return dict(words=timed(data["words"], fps, limit))
    if action not in ("apply", "preview"):
        raise ValueError("Неизвестная команда субтитров")
    words = timed(data["words"], fps, limit, strict=True)
    settings = karaoke.style(data["style"])
    font = resolve_font(session, data["font"]) if data.get("font") else None
    if action == "preview":
        return preview(canvas, settings, words, data["index"], limit, font)
    if old and data.get("replace") is not True:
        raise ValueError("Подтвердите замену существующей подсветки")
    track = destination(canvas, old, {integer(t, 0, 31, "track") for t in data["locked"]})
    folder = session.storage/("captions-" + secrets.token_hex(12))
    path = karaoke.compose(project, session.root, words, folder, settings=settings,
                           replace=True, preserve_text=True, track=track, font=font)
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
    if font:
        updated["karaokeEdit"]["font"] = data["font"]
    session.check(updated)
    return dict(project=updated)
