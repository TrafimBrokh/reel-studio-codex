"""Portable editor assets. Only known Studio recipes and project-local uploaded fonts."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

import grade
from tool_captions import MAX_FONT, face_name, resolve_font
from tool_grade import MAX_CUBE

GRADE = re.compile(r"grade-[a-f0-9]{32}\.mp4")
FONT = re.compile(r"[a-f0-9]{64}\.(ttf|otf)")
TABLE = re.compile(r"[a-f0-9]{64}\.cube")
FONTS = "REEL_STUDIO_SYNC_FONTS"
FLAT_GRADE = "Сохранён вид видео без параметров цветокоррекции. Проверьте исходник и таблицу LUT."
FLAT_FONT = "Сохранён вид титров без файла шрифта. Для правки подключите шрифт повторно."


def controls(note):
    settings = note["settings"]
    if not isinstance(settings, dict) or settings.keys() - grade.LIMITS.keys() - {"preset"}:
        raise ValueError("Недопустимые параметры цветокоррекции")
    grade.normalize(settings)
    label = note.get("lut")
    if label is not None and (not isinstance(label, str) or
                              not re.fullmatch(r"[^/\\\x00-\x1f]{1,200}\.cube", label, re.I)):
        raise ValueError("Недопустимое название LUT")
    return dict(settings=settings, lut=label)


def cube(file):
    if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_CUBE:
        raise ValueError("Проверьте размер и формат LUT")
    with tempfile.TemporaryDirectory() as tmp:
        grade.prepare_cube(file, Path(tmp)/"checked.cube")


def font(file, key):
    if (not isinstance(key, str) or not FONT.fullmatch(key) or file.is_symlink()
            or not file.is_file() or file.stat().st_size > MAX_FONT):
        raise ValueError("Недопустимый шрифт проекта")
    raw = file.read_bytes()
    if hashlib.sha256(raw).hexdigest() != key[:64]:
        raise ValueError("Шрифт проекта изменился")
    face_name(raw)


def selected_font(sync, project):
    edit = project.get("karaokeEdit")
    key = edit.get("font") if isinstance(edit, dict) else None
    if key:
        if os.environ.get(FONTS) == "1":
            try:
                file = resolve_font(sync, key)
                font(file, key)
                return file, key
            except (OSError, ValueError):
                pass
        sync.warnings.add(FLAT_FONT)
    return None, None


def grade_name(rendered, note):
    raw = json.dumps([rendered, note], sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    return "grade-" + hashlib.sha256(raw).hexdigest()[:32] + ".mp4"
