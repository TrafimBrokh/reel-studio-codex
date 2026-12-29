"""One private, persistent queue of allowlisted tasks per local editor project."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from task_run import FILES

LIBRARY = Path.home()/".local/share/reel-studio/tasks"
RUNNER = Path(__file__).with_name("task_run.py").resolve()
FINISHED = ("done", "cancelled", "failed")
INTERVALS = (0, 3600, 86400, 604800)


def schedule(data, now):
    kind, title = data["kind"], data["title"]
    due, interval, confirm = data.get("due"), data.get("interval", 0), data.get("confirm", False)
    if not isinstance(kind, str) or kind not in FILES:
        raise ValueError("Неизвестный тип задачи")
    if not isinstance(title, str) or not title.isprintable() or not 1 <= len(title.strip()) <= 80:
        raise ValueError("Укажите название до 80 символов")
    if type(interval) is not int or interval not in INTERVALS or type(confirm) is not bool:
        raise ValueError("Проверьте параметры повтора")
    if due is not None and (type(due) is not int or not now-60 <= due <= 4102444800):
        raise ValueError("Выберите дату в будущем до 2100 года")
    return dict(kind=kind, title=title.strip(), due=due or now, interval=interval, confirm=confirm,
                state="scheduled" if due and due > now else "queued", notice=None, message="")


def event(row, state, message):
    row.update(state=state, notice=secrets.token_hex(8), message=message)


def next_run(row, now):
    step = row["interval"]
    row["due"] += max(1, (now-row["due"])//step + 1) * step
    row["state"] = "scheduled"


def stop_process(proc):
    # The isolated group includes any FFmpeg processes launched by the renderer.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


class Queue:
    def __init__(self, session):
        self.session = session
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.error = ""
        # Never treat a downloaded project directory as trusted automation state.
        key = hashlib.sha256(os.fsencode(session.path)).hexdigest()
        folder = LIBRARY/key
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.path = folder/"tasks.json"
        if LIBRARY.is_symlink() or folder.is_symlink() or self.path.is_symlink():
            raise ValueError("Проверьте каталог задач")
        fd = os.open(folder/"queue.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        self.guard = os.fdopen(fd, "r+b")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.rows = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else []
            for row in self.rows:
                if row["state"] == "running":
                    event(row, "failed", "Редактор закрылся во время работы. Повторите запуск.")
            if self.rows:
                self.save()
            self.thread = threading.Thread(target=self.worker, name="reel-tasks", daemon=True)
            self.thread.start()
        except BaseException as exc:
            self.guard.close()
            if isinstance(exc, BlockingIOError):
                raise ValueError("Задачами уже управляет другая сессия проекта") from exc
            raise

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join()
        self.guard.close()

    def save(self):
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
            tmp = Path(file.name)
            try:
                file.write(json.dumps(self.rows, ensure_ascii=False, allow_nan=False).encode())
                file.flush()
                os.fsync(file.fileno())
                tmp.replace(self.path)
            except BaseException:
                tmp.unlink(missing_ok=True)
                self.error = "Не удалось записать очередь. Проверьте место на диске и откройте проект заново."
                self.stop.set()
                raise

    def snapshot(self):
        with self.lock:
            if self.error:
                raise ValueError(self.error)
            return {"tasks": [dict(row) for row in self.rows]}

    def download(self, row):
        # Only a server-generated identifier and a fixed output basename can enter the URL map.
        code, name = row["result"], row["filename"]
        if not re.fullmatch(r"[a-f0-9]{24}", code) or name not in FILES.values():
            raise ValueError("Некорректный результат")
        path = self.session.root/"exports"/("task-"+code)/name
        if not path.is_file() or path.resolve() != path:
            raise ValueError("Файл перемещён или удалён")
        return {"url": self.session.serve(path), "filename": name}

    def update(self, data):
        with self.lock:
            if self.stop.is_set():
                raise ValueError(self.error or "Очередь остановлена")
            op, now = data["action"], int(time.time())
            if op == "create":
                if len(self.rows) >= 100:
                    raise ValueError("Удалите завершённые задачи из списка")
                self.rows.append(dict(schedule(data, now), id=secrets.token_hex(12), runs=0))
            else:
                row = next((r for r in self.rows if r["id"] == data["id"]), None)
                if row is None:
                    raise ValueError("Задача не найдена")
                state = row["state"]
                if op == "download" and row.get("result"):
                    return self.download(row)
                if op == "read" and state != "waiting" and row["notice"] and data.get("notice") == row["notice"]:
                    row["notice"] = None
                elif op == "edit" and state != "running":
                    row.update(schedule(data, now))
                elif op == "remove" and state in FINISHED:
                    self.rows.remove(row)
                elif op == "cancel" and state not in FINISHED:
                    event(row, "cancelled", "Задача отменена")
                elif op == "start" and state in ("scheduled", *FINISHED):
                    row.update(state="queued", due=now, notice=None, message="")
                elif op == "reply" and state == "waiting" and data.get("notice") == row["notice"]:
                    self.reply(row, data["answer"], now)
                else:
                    raise ValueError("Состояние задачи изменилось. Проверьте список.")
            self.save()
            self.wake.set()
            return self.snapshot()

    @staticmethod
    def reply(row, answer, now):
        if answer == "run":
            row["state"] = "approved"
        elif answer == "later":
            row.update(state="scheduled", due=now+600)
        elif answer == "skip" and row["interval"]:
            next_run(row, now)
        else:
            raise ValueError("Выберите ответ из списка")
        row.update(notice=None, message="")

    def claim(self):
        with self.lock:
            now = int(time.time())
            for row in sorted(self.rows, key=lambda r: r["due"]):
                if row["state"] not in ("approved", "queued", "scheduled") or row["due"] > now:
                    continue
                if row["confirm"] and row["state"] != "approved":
                    event(row, "waiting", "Запустить задачу для последней сохранённой версии?")
                    self.save()
                    continue
                row.update(state="running", started=now, runs=row["runs"]+1, message="", notice=None)
                self.save()
                return row

    def worker(self):
        try:
            while not self.stop.is_set():
                self.wake.clear()
                row = self.claim()
                if row is None:
                    self.wake.wait(1)
                    continue
                try:
                    self.execute(row)
                except Exception as exc:
                    with self.lock:
                        if row["state"] == "running":
                            event(row, "failed", str(exc)[-400:] or "Задача прервана")
                            self.save()
        except Exception as exc:
            self.error = self.error or str(exc) or "Ошибка очереди"
            self.stop.set()

    def execute(self, row):
        session = self.session
        with session.lock:
            # Snapshot only registered media from the latest saved edit, with absolute paths.
            if (session.path.is_symlink() or session.path.stat().st_size != len(session.raw)
                    or session.path.read_bytes() != session.raw):
                raise ValueError("Проект изменён на диске. Откройте его заново.")
            project = session.check(session.project)
        exports = session.root/"exports"
        if exports.is_symlink():
            raise ValueError("Проверьте папку экспорта")
        exports.mkdir(exist_ok=True)
        code = secrets.token_hex(12)
        stage = exports/(".task-"+code)
        try:
            with tempfile.TemporaryDirectory(dir=session.cache) as folder:
                src = Path(folder)/"project.json"
                src.write_text(json.dumps(project, allow_nan=False), encoding="utf-8")
                with self.lock:
                    if row["state"] != "running":
                        return
                    kind = row["kind"]
                cmd = [sys.executable, "-B", str(RUNNER), kind, str(src), "--out", str(stage)]
                with tempfile.TemporaryFile(dir=folder) as log:
                    with subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=log) as proc:
                        while proc.poll() is None:
                            if self.stop.wait(.15) or row["state"] != "running":
                                stop_process(proc)
                                raise ValueError("Работа прервана. Повторите запуск.")
                        if proc.returncode:
                            log.seek(max(0, log.tell()-1200))
                            raise ValueError(log.read().decode("utf-8", "replace").strip())
            with self.lock:
                if row["state"] != "running":
                    return
                name = FILES[row["kind"]]
                if not (stage/name).is_file() or not (stage/name).stat().st_size:
                    raise ValueError("Нет результата")
                stage.rename(exports/("task-"+code))
                now = int(time.time())
                row.update(result=code, filename=name, completed=now)
                event(row, "done", "Файл готов")
                if row["interval"]:
                    next_run(row, now)
                self.save()
        finally:
            if stage.is_dir() and not stage.is_symlink():
                shutil.rmtree(stage, ignore_errors=True)


def get_queue(session):
    with session.lock:
        if not getattr(session, "task_queue", None):
            session.task_queue = Queue(session)
        return session.task_queue


@contextmanager
def scheduler(session):
    """Keep normal editing available if another instance owns the queue."""
    try:
        get_queue(session)
    except (ValueError, KeyError, TypeError, OSError):
        pass  # The panel reports the storage/lock error when queried.
    try:
        yield
    finally:
        if getattr(session, "task_queue", None):
            session.task_queue.close()
            session.task_queue = None


def status(session):
    return get_queue(session).snapshot()


def handle(session, data):
    if data["action"] == "list":
        return status(session)
    if data["action"] in ("create", "edit"):
        if not session.project["clips"]:
            raise ValueError("Добавьте клипы и сохраните проект")
        session.check(session.project)
    return get_queue(session).update(data)
