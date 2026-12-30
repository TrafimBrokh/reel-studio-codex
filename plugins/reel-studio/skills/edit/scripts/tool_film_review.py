"""Review a specific editor snapshot off the HTTP request thread."""
import copy
import json
import os
import secrets
import sys
import threading

import film_review
import timeline
import visual_repair


def _model():
    return os.environ.get("REEL_REVIEW_MODEL", "").strip()


def _media_key(session, project):
    # A same-path replacement must not inherit the previous file's review.
    stamp = []
    for path in sorted(set(session.media_paths(project))):
        info = (session.root/path).stat()
        stamp.append((path, info.st_ino, info.st_size, info.st_mtime_ns))
    return stamp


def _same(job, data, session):
    return (job["project"] == data["project"] and
            job["stamp"] == _media_key(session, data["project"]))


def _status(session, data):
    job = getattr(session, "film_job", None)
    if not job:
        return dict(state="idle", model=bool(_model()), faces=sys.platform == "darwin",
                    reuse=_reuse(session, data["project"]) is not None)
    return dict(job["view"], current=_same(job, data, session), model=bool(_model()),
                faces=sys.platform == "darwin", reuse=_reuse(session, data["project"]) is not None)


def _reuse(session, project):
    last = session.last_full_export
    if not last or last[0] != project or not last[1].is_file() or last[1].is_symlink():
        return None
    if any(item[-1] > last[1].stat().st_mtime_ns for item in _media_key(session, project)):
        return None
    return last[1]


def _run(session, job, folder, video, options):
    def stage(name):
        with session.lock:
            job["view"]["stage"] = name

    try:
        # Keep the original editor fields (e.g. locks and recipes) in the private snapshot.
        raw = copy.deepcopy(job["project"])
        visual_repair._relink(raw, session.root, folder)
        file = folder/"project.json"
        with file.open("x", encoding="utf-8") as stream:
            json.dump(raw, stream, ensure_ascii=False, allow_nan=False, indent=2)
        if video is None:
            video = timeline.render(job["project"], session.root, folder/"original")
        review_dir = folder/"analysis"
        report = film_review.review(video, review_dir, project=file, progress=stage, **options)
        repair = report.get("repair") or {}
        with session.lock:
            if job["stamp"] != _media_key(session, job["project"]):
                raise ValueError("Исходники изменились. Запустите проверку снова.")
            session.last_full_export = (job["project"], video)
            links = dict(original=session.serve(video), html=session.serve(review_dir/"review.html"),
                         json=session.serve(review_dir/"review.json"))
            if repair.get("video") and repair.get("changes"):
                links["fixed"] = session.serve(review_dir/"repair"/"export"/"export.mp4")
            job["view"] = dict(id=job["id"], state="done", report=report, links=links,
                               folder=folder.name)
    except Exception as exc:
        with session.lock:
            job["view"] = dict(id=job["id"], state="error", error=str(exc)[:420] or "Сбой проверки.")


def _locks(data):
    locks = data.get("locked", [])
    if not isinstance(locks, list) or not all(type(v) is int and 0 <= v < 32 for v in locks):
        raise ValueError("Проверьте заблокированные дорожки.")
    return set(locks)


def _apply(session, job, data):
    if (not job or job["id"] != data.get("id") or job["view"]["state"] != "done" or
            not _same(job, data, session)):
        raise ValueError("Монтаж изменился. Проверьте текущую версию.")
    edits = (job["view"]["report"].get("repair") or {}).get("changes", [])
    if not edits or "fixed" not in job["view"]["links"]:
        raise ValueError("Нет проверенных исправлений.")
    proposal = copy.deepcopy(job["project"])
    clips = {c["id"]: c for c in proposal["clips"]}
    blocked = _locks(data)
    for change in edits:
        clip = clips[change["clipId"]]
        if clip["track"] in blocked:
            raise ValueError("Дорожка заблокирована. Повторите проверку.")
        # Only the deterministic repair engine can propose these numeric fields.
        allowed = {"x", "y", "fontSize", "scale"} if clip["kind"] == "text" else {"at", "duration", "offset"}
        if not (change["updated"].keys() <= allowed):
            raise ValueError("Неизвестный тип правки.")
        clip.update(change["updated"])
    session.check(proposal)
    return dict(project=proposal)


def handle(session, data):
    """Studio holds its RLock only during snapshot, polling and validation."""
    action = data.get("action")
    job = getattr(session, "film_job", None)
    if action == "status":
        return _status(session, data)
    if action == "apply":
        return _apply(session, job, data)
    if action != "start":
        raise ValueError("Неизвестная команда проверки.")
    if job and job["view"]["state"] == "running":
        raise ValueError("Проверка уже запущена.")
    if session.state["state"] == "running":
        raise ValueError("Дождитесь окончания экспорта.")
    project = data["project"]
    session.check(project)
    flags = {k: data.get(k, False) for k in ("faces", "vision", "fix")}
    if any(type(x) is not bool for x in flags.values()):
        raise ValueError("Проверьте параметры анализа.")
    model = _model() if flags["vision"] else None
    if model == "":
        raise ValueError("Сначала настройте локальную модель Ollama.")
    csv = data.get("csv")
    if csv is not None and (not isinstance(csv, str) or len(csv.encode()) > 2*1024**2):
        raise ValueError("Используйте CSV до 2 МиБ.")
    opts = dict(csv_text=csv, model=model, faces=flags["faces"], fix=flags["fix"], locked=sorted(_locks(data)))
    exports = session.root/"exports"
    if exports.is_symlink():
        raise ValueError("Папка экспорта не должна быть ссылкой.")
    exports.mkdir(mode=0o700, exist_ok=True)
    key = secrets.token_hex(8)
    folder = exports/("review-"+key)
    video = _reuse(session, project)
    stamp = _media_key(session, project)
    folder.mkdir(mode=0o700)
    job = dict(id=key, project=copy.deepcopy(project), stamp=stamp,
               view=dict(id=key, state="running", stage="quality" if video else "render"))
    session.film_job = job
    threading.Thread(target=_run, args=(session, job, folder, video, opts), daemon=False).start()
    return _status(session, data)
