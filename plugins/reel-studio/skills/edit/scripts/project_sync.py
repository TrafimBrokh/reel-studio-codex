"""Synchronise v2 projects via an explicitly selected, locally mounted sync folder."""
import argparse
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

import versions
import sync_attachments as attachments
from project import MEDIA, media_info, validate
from studio import MAX_JSON, directory, encoded, replace

ENV = "REEL_STUDIO_SYNC_DIR"
EXTRA = "REEL_STUDIO_SYNC_MEDIA_DIR"
KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
DIGEST = re.compile(r"[0-9a-f]{64}")
MEDIA_ID = re.compile(r"[0-9a-f]{64}[.](" + "|".join(MEDIA) + r")")


def require(ok, message="Повреждены данные синхронизации"):
    if not ok:
        raise ValueError(message)


def approved(env):
    name = os.environ.get(env)
    require(name, f"Задайте {env} перед запуском редактора")
    path = Path(name).expanduser()
    require(path.is_absolute() and not path.is_symlink() and path.is_dir(),
            f"Укажите существующую папку для {env}")
    return path.resolve(strict=True)


def folder():
    return directory(approved(ENV)/"ReelStudio-v1")


def keys():
    return sorted(p.name for p in folder().iterdir()
                  if KEY.fullmatch(p.name) and not p.is_symlink() and p.is_dir())


def regular(path):
    require(not path.is_symlink() and path.is_file() and path.resolve(strict=True) == path,
            "Файл отсутствует или является ссылкой. Дождитесь загрузки всех файлов.")
    return path


def read(path):
    require(regular(path).stat().st_size <= MAX_JSON, "Слишком большой файл JSON")
    return path.read_bytes()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def stream_hash(source, dest=None):
    value = hashlib.sha256()
    with regular(source).open("rb") as stream:
        while True:
            chunk = stream.read(1024**2)
            if not chunk:
                return value.hexdigest()
            value.update(chunk)
            if dest is not None:
                dest.write(chunk)


@lru_cache(maxsize=16384)
def fingerprint(path, inode, modified, changed, size):
    return stream_hash(path)


def checksum(path):
    stat = regular(path).stat()
    return fingerprint(path, stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)


def transfer(source, target, expected):
    if target.exists() or target.is_symlink():
        require(checksum(target) == expected, "Ошибка проверки целостности медиа")
        return
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp)/"media"
        with staged.open("xb") as file:
            require(stream_hash(source, file) == expected, "Файл изменился или загружен не полностью")
            file.flush()
            os.fsync(file.fileno())
        # Only identical content ever shares a filename, including during simultaneous publishes.
        staged.replace(target)


def put(folder, item):
    raw = json.dumps(item, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    require(len(raw) <= MAX_JSON, "Слишком большой файл JSON")
    key = digest(raw)
    path = folder/(key + ".json")
    if path.exists() or path.is_symlink():
        require(read(path) == raw)
    else:
        replace(path, raw)
    return key


def get(folder, key):
    require(isinstance(key, str) and DIGEST.fullmatch(key))
    raw = read(folder/(key + ".json"))
    require(digest(raw) == key, "Ошибка проверки целостности JSON")
    return json.loads(raw)


def media_fields(project):
    """Only these v2 media fields can cause file access. Never walk arbitrary metadata."""
    for clip in project["clips"]:
        if clip["kind"] == "text":
            require("path" not in clip)
            continue
        yield clip, "path"
        for field in ("audioFx", "speedCurve"):
            if field in clip:
                state = clip[field]
                for key in ("source", "original", "rendered"):
                    if key in state:
                        yield state, key
    for reference in project.get("referenceLinks", []):
        if reference.get("path"):
            yield reference, "path"


def imports(storage):
    path = storage/"imports.json"
    if not path.exists() and not path.is_symlink():
        return []
    names = json.loads(read(path))
    require(isinstance(names, list) and all(isinstance(n, str) and Path(n).name == n and
                                           Path(n).suffix.lower()[1:] in MEDIA for n in names))
    return names


class Sync:
    def __init__(self, path, key):
        require(isinstance(key, str) and KEY.fullmatch(key), "Код проекта — до 48 знаков a–z, 0–9, _ и -")
        path = Path(path).expanduser()
        require(path.suffix.lower() == ".json" and not path.is_symlink())
        self.path = path.parent.resolve(strict=True)/path.name
        self.root = self.path.parent
        self.storage = directory(directory(self.root/".reel-studio")/path.name)
        self.state = self.storage/"sync.json"
        self.key = key
        self.warnings = set()
        self.cloud = folder()/key
        require(not self.cloud.is_symlink() and self.cloud.parent not in self.path.parents)
        self.records = self.cloud/"records"
        self.timelines = self.cloud/"timelines"
        self.media = self.cloud/"media"
        for p in (self.records, self.timelines, self.media):
            require(not p.is_symlink())

    def linked(self):
        if not self.state.exists() and not self.state.is_symlink():
            return {}
        link = json.loads(read(self.state))
        require(link["key"] == self.key, "Этот файл уже связан с другим проектом")
        return link

    def remember(self, heads, raw):
        replace(self.state, encoded(dict(key=self.key, heads=heads, local=digest(raw))))

    def history(self):
        records, parents = {}, set()
        if self.records.exists():
            for path in self.records.iterdir():
                if path.suffix != ".json" or not DIGEST.fullmatch(path.stem):
                    continue
                row = get(self.records, path.stem)
                require(row["format"] == 1 and isinstance(row["parents"], list)
                        and all(isinstance(p, str) and DIGEST.fullmatch(p) for p in row["parents"])
                        and isinstance(row["name"], str) and isinstance(row["created"], str))
                records[path.stem] = row
                parents.update(row["parents"])
        require(parents <= records.keys(), "История ещё загружается. Обновите список позже.")
        return records, sorted(records.keys() - parents)

    def status(self):
        records, heads = self.history()
        link = self.linked()
        rows = [dict(id=k, name=r["name"], created=r["created"], head=k in heads) for k, r in records.items()]
        rows.sort(key=lambda r: (r["head"], r["created"]), reverse=True)
        return dict(key=self.key, linked=bool(link), heads=heads, history=rows, warnings=sorted(self.warnings),
                    conflict=len(heads) > 1, incoming=link.get("heads", []) != heads)

    def push(self, registered=()):
        records, heads = self.history()
        link = self.linked()
        require(heads == link.get("heads", []) and (heads or not link),
                "В общей папке другая версия. Сначала получите изменения.")
        raw = read(self.path)
        copies = {}
        local = imports(self.storage)
        snapshots = versions.list_versions(self.path)
        # Reuse completed snapshots even if their original source was later removed or changed.
        saved = {v["id"]: v for head in heads for v in records[head]["versions"]}
        pending = [info for info in snapshots if info["id"] not in saved]
        projects = [json.loads(raw)] + [versions.load_version(self.path, info["id"]) for info in pending]
        roots = {self.root}
        if os.environ.get(EXTRA):
            roots.add(approved(EXTRA))
        known = {self.root/clip["path"] for project in projects for clip in project["clips"]
                 if clip.get("kind") != "text"}
        known.update(self.storage/name for name in local)
        known.update(self.root/name for name in registered)
        # A previous cut can be the only remaining record of a dry source after a grade.
        if any(attachments.GRADE.fullmatch(p.name) for p in known):
            for meta in snapshots:
                if meta["id"] in saved:
                    previous = versions.load_version(self.path, meta["id"])
                    known.update(self.root/c["path"] for c in previous["clips"] if c.get("path"))

        def portable(path):
            clean = Path(os.path.abspath(path))
            require(path in known and roots.intersection(clean.parents) and self.cloud.parent not in clean.parents,
                    f"Импортируйте файлы в папку проекта или укажите {EXTRA}")
            if path not in copies:
                require(path.resolve(strict=True) == clean, "Ссылки на файлы не поддерживаются")
                regular(clean)
                media_info(clean)
                copies[path] = checksum(clean) + clean.suffix.lower()
            return copies[path]

        def recipe(video):
            # Do not accept client-supplied settings or source paths in place of a local sidecar.
            note = json.loads(read(video.with_suffix(".json")))
            result = attachments.controls(note)
            source = self.root/note["source"]
            require(not Path(note["source"]).is_absolute() and source in known
                    and MEDIA.get(source.suffix.lower()[1:]) == "video")
            if result["lut"]:
                table = video.with_suffix(".cube")
                attachments.cube(regular(table))
                result["table"] = checksum(table) + ".cube"
            result["source"] = portable(source)
            if result["lut"]:
                copies[table] = result["table"]
            return result

        library = sorted({portable(self.storage/n) for n in local})
        envelopes = []
        for item in projects:
            fields = list(media_fields(item))
            references = {id(ref) for ref in item.get("referenceLinks", [])}
            grades, flattened = {}, False
            for i, (obj, field) in enumerate(fields):
                # A reversible effect can retain an unregistered external filename for Reset.
                # Its approved dry copy is sufficient. Never open an arbitrary metadata path.
                if field == "original" and self.root/obj[field] not in known:
                    obj[field] = obj["source"]
                path = self.root/obj[field]
                if id(obj) in references:
                    require(path in known and MEDIA.get(path.suffix.lower()[1:]) == "video",
                            "Добавьте связанное видео в медиатеку перед синхронизацией")
                portable(path)
                if path.parent == self.storage and attachments.GRADE.fullmatch(path.name):
                    try:
                        grades[str(i)] = recipe(path)
                    except (OSError, ValueError, TypeError, KeyError, AttributeError):
                        flattened = True
                        self.warnings.add(attachments.FLAT_GRADE)
            validate(item, self.root, allow_empty=True)
            for obj, field in fields:
                obj[field] = copies[self.root/obj[field]]
            file, font = attachments.selected_font(self, item)
            if font:
                copies[file] = font
            # Keep auxiliary data separate from user metadata, including arbitrary extension fields.
            envelopes.append(dict(format="studio-sidecars-1", project=item, grades=grades,
                                  font=font, flattened=flattened) if grades or font or flattened else item)

        # Publish the small record last. Interrupted transfers can be retried without losing history.
        for path in (self.cloud, self.media, self.timelines, self.records):
            directory(path)
        for src, name in copies.items():
            transfer(Path(os.path.abspath(src)), self.media/name, name[:64])
        ids = [put(self.timelines, item) for item in envelopes]
        for meta, tid in zip(pending, ids[1:]):
            saved[meta["id"]] = dict(id=meta["id"], name=meta["name"], created=meta["created"], timeline=tid)
        history = [saved[meta["id"]] for meta in snapshots]
        body = dict(format=1, name=projects[0].get("name", "Reel Studio"), timeline=ids[0],
                    imports=library, versions=history)
        require(read(self.path) == raw and self.history()[1] == heads, "Проект изменился. Обновите список.")
        if len(heads) == 1 and all(records[heads[0]][k] == v for k, v in body.items()):
            key = heads[0]
        else:
            key = put(self.records, dict(body, parents=heads, created=datetime.now(timezone.utc).isoformat()))
        self.remember([key], raw)
        return key

    def pull(self, revision=None, expected=None, allow_replace=False, session=None):
        records, heads = self.history()
        require(heads and (expected is None or expected == heads), "Обновите список версий")
        if revision is None:
            require(len(heads) == 1, "Конфликт версий. Явно выберите одну из них.")
            revision = heads[0]
        require(revision in records, "Выберите версию из истории")
        row = records[revision]
        link = self.linked()
        old = read(self.path) if self.path.exists() else None
        local = imports(self.storage)
        if not link:
            require((old is None or not json.loads(old)["clips"]) and not local and not versions.list_versions(self.path),
                    "Для другого проекта откройте новый пустой монтаж")
        elif not allow_replace:
            require(old and digest(old) == link["local"] and heads == [revision],
                    "Есть местные изменения или выбран откат. Подтвердите замену.")
        checked = {}

        def download(name, alias=None):
            require(isinstance(name, str) and MEDIA_ID.fullmatch(name), "Недопустимый путь к медиа")
            filename = alias or ("sync-" + name)
            if filename not in checked:
                file = self.storage/filename
                transfer(self.media/name, file, name[:64])
                media_info(file)
                checked[filename] = file
            return checked[filename]

        def restore_grade(rendered, record):
            require(isinstance(rendered, str) and rendered.endswith(".mp4"))
            note = attachments.controls(record)
            original = download(record["source"])
            require(media_info(original)["kind"] == "video")
            incoming.append(original.name)
            note["source"] = str(original.relative_to(self.root))
            file = download(rendered, attachments.grade_name(rendered, record))
            if note["lut"]:
                key = record["table"]
                require(isinstance(key, str) and attachments.TABLE.fullmatch(key))
                src = regular(self.media/key)
                require(src.stat().st_size <= attachments.MAX_CUBE)
                dest = file.with_suffix(".cube")
                transfer(src, dest, key[:64])
                attachments.cube(dest)
            sidecar = file.with_suffix(".json")
            if sidecar.exists() or sidecar.is_symlink():
                require(json.loads(read(sidecar)) == note)
            else:
                replace(sidecar, encoded(note))
            return file

        def restore(tid):
            data = get(self.timelines, tid)
            grades, font = {}, None
            if data.get("format") == "studio-sidecars-1" and "version" not in data:
                if data.get("flattened"):
                    self.warnings.add(attachments.FLAT_GRADE)
                grades, font, data = data["grades"], data["font"], data["project"]
                require(isinstance(grades, dict))
            if isinstance(data.get("karaokeEdit"), dict) and data["karaokeEdit"].get("font"):
                if font and os.environ.get(attachments.FONTS) == "1":
                    require(isinstance(font, str) and attachments.FONT.fullmatch(font)
                            and data["karaokeEdit"]["font"] == font)
                    source = regular(self.media/font)
                    attachments.font(source, font)
                    transfer(source, self.storage/("caption-font-" + font), font[:64])
                else:
                    self.warnings.add(attachments.FLAT_FONT)
            references = {id(r) for r in data.get("referenceLinks", [])}
            for i, (obj, key) in enumerate(media_fields(data)):
                recipe = grades.pop(str(i), None)
                file = restore_grade(obj[key], recipe) if recipe else download(obj[key])
                if id(obj) in references:
                    require(media_info(file)["kind"] == "video")
                if key != "path" or id(obj) in references:
                    incoming.append(file.name)
                obj[key] = str(file.relative_to(self.root))
            require(not grades)
            defaults = validate(data, self.root, allow_empty=True)
            require(len(encoded(data)) <= MAX_JSON)
            return data, defaults

        incoming = [download(n).name for n in row["imports"]]
        data, defaults = restore(row["timeline"])
        history = directory(self.storage/"versions")
        additions = []
        for meta in row["versions"]:
            vid = meta["id"]
            require(isinstance(vid, str) and versions.ID.fullmatch(vid)
                    and isinstance(meta["name"], str) and 1 <= len(meta["name"]) <= 120
                    and meta["name"].isprintable() and isinstance(meta["created"], str))
            dest = history/vid
            require(not dest.is_symlink())
            if not dest.exists():
                snapshot, _ = restore(meta["timeline"])
                info = dict(id=vid, created=meta["created"], name=meta["name"], clips=len(snapshot["clips"]))
                additions.append((dest, info, snapshot))
        # Wait until all downloaded content passes verification before changing local project files.
        require(self.history()[1] == heads and (read(self.path) if self.path.exists() else None) == old,
                "Проект изменился. Обновите список.")
        for dest, info, snapshot in additions:
            with tempfile.TemporaryDirectory(dir=history) as tmp:
                stage = directory(Path(tmp)/"snapshot")
                replace(stage/"project.json", encoded(snapshot))
                replace(stage/"info.json", encoded(info))
                stage.rename(dest)
        names = sorted(set(local + incoming))
        if names != local:
            replace(self.storage/"imports.json", encoded(names))
        if session is not None:
            for field in ("name", "width", "height", "fps", "background"):
                data.setdefault(field, defaults[field])
            for file in checked.values():
                session.add(str(file.relative_to(self.root)))
            session.save(data)
        else:
            new = encoded(data)
            if old != new:
                if old is not None:
                    versions.snapshot(self.path, "Перед синхронизацией", raw=old)
                replace(self.path, new)
        # A deliberate rollback or branch choice will be published as a new child of all seen heads.
        self.remember(heads, read(self.path))
        return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("list")
    for action in ("push", "pull", "status"):
        command = modes.add_parser(action)
        command.add_argument("project", type=Path)
        command.add_argument("key")
        if action == "pull":
            command.add_argument("--revision", help="Full revision ID from status")
            command.add_argument("--replace", action="store_true", help="Allow local rollback or conflict resolution")
    args = parser.parse_args()
    try:
        if args.action == "list":
            result = keys()
        else:
            sync = Sync(args.project, args.key)
            if args.action == "push":
                sync.push()
            elif args.action == "pull":
                sync.pull(args.revision, allow_replace=args.replace)
            result = sync.status()
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
