"""Inspect a registered local video and propose an editable reference-style change."""
from pathlib import Path
import tempfile

import stylematch


def handle(session, data):
    path = data.get("path")
    asset = session.assets.get(path) if isinstance(path, str) else None
    if not asset or asset["kind"] != "video":
        raise ValueError("Выберите видео из медиатеки проекта.")
    mode = data.get("mode")
    if mode not in ("text", "transition"):
        raise ValueError("Выберите оформление текста или переход.")
    start, end = data.get("start"), data.get("end")
    if (type(start) not in (int, float) or not 0 <= start < asset["duration"] or
            (end is not None and (type(end) not in (int, float) or not start < end <= asset["duration"]))):
        raise ValueError("Укажите момент или границы фрагмента внутри ролика.")
    source = session.root/path
    project, ids = data["project"], data.get("ids", [])
    available = {c["id"] for c in project["clips"]}
    if not isinstance(ids, list) or not all(isinstance(k, str) and k in available for k in ids):
        raise ValueError("Выберите клипы текущего проекта.")
    with tempfile.TemporaryDirectory() as work:
        try:
            detail = stylematch.inspect_style(
                source, stylematch.probe(source), Path(work), at=start if end is None else None,
                span=(start, end) if end is not None else None,
                text=mode == "text", transition=mode == "transition")
        except (OSError, ValueError) as error:
            reason = " Для текста нужны macOS и Swift." if mode == "text" else ""
            raise ValueError("Не удалось прочитать кадр. Выберите другой момент."+reason) from error
    if mode == "text":
        if not detail.get("titleStyle"):
            raise ValueError("Текст не найден. Выберите кадр с контрастным заголовком.")
        detail.update(stylematch.title_fields(detail, project.get("width", 1080), project.get("height", 1920)))
    elif not detail["transition"]:
        raise ValueError("Не удалось определить переход. Выберите середину склейки.")
    if not ids:
        return dict(detail=detail)
    try:
        edited, touched = stylematch.transfer(project, detail, mode, ids)
    except ValueError as error:
        raise ValueError("Проверьте соседство клипов, длину и существующие ключи яркости и переходы.") from error
    session.check(edited)
    return dict(detail=detail, project=edited, touched=touched)
