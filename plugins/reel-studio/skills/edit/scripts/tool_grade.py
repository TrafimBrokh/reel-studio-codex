"""Non-destructive clip grading for Studio. Only the server chooses file paths."""
import base64
import copy
import io
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from PIL import Image

import grade
from project import media_info, number

MAX_CUBE = 10 * 1024**2


def recipe(session, video):
    # A browser can edit project JSON. Always recover the original and the LUT from
    # a server-created sidecar beside a registered, generated video in this project.
    if video.parent != session.storage or not re.fullmatch(r"grade-[a-f0-9]{32}\.mp4", video.name):
        return None
    sidecar = video.with_suffix(".json")
    if sidecar.is_symlink() or not sidecar.is_file():
        return None
    saved = json.loads(sidecar.read_text(encoding="utf-8"))
    if Path(saved["source"]).is_absolute():
        raise ValueError("Ожидался относительный путь к исходнику")
    return saved


def stage_lut(upload, saved, video, dest):
    if upload is None:
        return None
    if upload == "saved" and saved and saved.get("lut"):
        src = video.with_suffix(".cube")
        if src.is_symlink() or not src.is_file() or src.stat().st_size > MAX_CUBE:
            raise ValueError("Выберите .cube заново")
        os.link(src, dest)
        return saved["lut"]
    if not isinstance(upload, dict):
        raise ValueError("Выберите файл .cube")
    name, text = upload.get("name"), upload.get("text")
    if (not isinstance(name, str) or not re.fullmatch(r"[^/\\\x00-\x1f]{1,200}\.cube", name, re.I)
            or not isinstance(text, str) or not 0 < len(text.encode("utf-8")) <= MAX_CUBE):
        raise ValueError("Выберите файл .cube до 10 МиБ")
    dest.write_text(text, encoding="utf-8")
    return name


def preview(source, clip, at, settings, folder):
    t = number(at, 0, clip["duration"], "time")
    seconds = clip["offset"] + t * clip["speed"]
    output = grade.process(source, folder/"compare.png", settings, folder, at=seconds)
    with Image.open(output) as frame:
        frame.thumbnail((1600, 900))
        png = io.BytesIO()
        frame.save(png, "PNG")
    return {"image": "data:image/png;base64," + base64.b64encode(png.getvalue()).decode("ascii")}


def handle(session, data):
    project = copy.deepcopy(data["project"])
    checked = session.check(project)
    clip = next((c for c in checked["clips"] if c["id"] == data["id"]), None)
    if not clip or clip["kind"] != "video":
        raise ValueError("Выберите видеоклип на таймлайне")
    raw = next(c for c in project["clips"] if c["id"] == clip["id"])
    video = Path(clip["path"])
    saved = recipe(session, video)
    source = session.root/saved["source"] if saved else video
    if media_info(source)["alpha"]:
        raise ValueError("Выберите видео без прозрачности")
    action = data["action"]
    if action == "inspect":
        return {"limits": grade.LIMITS, "presets": grade.PRESETS, "graded": bool(saved),
                "settings": saved["settings"] if saved else {}, "lut": saved and saved.get("lut")}
    if action == "restore" and saved:
        raw["path"] = saved["source"]
        session.add(raw["path"])
        session.check(project)
        return {"project": project}
    if action not in ("preview", "apply"):
        raise ValueError("Неизвестная операция цветокоррекции")
    settings = data.get("settings", {})
    if not isinstance(settings, dict) or settings.keys() - grade.LIMITS.keys() - {"preset"}:
        raise ValueError("Недопустимые параметры цветокоррекции")
    grade.normalize(settings)
    with tempfile.TemporaryDirectory(dir=session.storage) as tmp:
        folder = Path(tmp)
        lut = folder/"input.cube"
        label = stage_lut(data.get("cube"), saved, video, lut)
        controls = dict(settings, lut=lut.name) if label else settings
        if action == "preview":
            return preview(source, clip, data["time"], controls, folder)
        # Keep the whole source so offsets, speed, split points and later trims still work.
        rendered = grade.process(source, folder/"graded.mp4", controls, folder)
        note = {"source": session.relative(source), "settings": settings, "lut": label}
        info = folder/"recipe.json"
        info.write_text(json.dumps(note, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        dest = session.storage/("grade-" + secrets.token_hex(16) + ".mp4")
        raw["path"] = session.relative(dest)
        os.link(info, dest.with_suffix(".json"))
        if label:
            os.link(lut, dest.with_suffix(".cube"))
        os.link(rendered, dest)
        session.add(raw["path"])
        session.check(project)
    return {"project": project}
