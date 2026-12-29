"""Save and recover named snapshots of an editable Reel Studio timeline."""
import argparse
import json
import os
import re
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ID = re.compile(r"[0-9a-f]{24}")


def _path(project):
    project = Path(project).expanduser()
    if project.suffix.lower() != ".json" or project.is_symlink():
        raise ValueError("Choose a project JSON file without a symlink")
    return project.parent.resolve(strict=True) / project.name


def _history(path, create=False):
    folder = path.parent
    for part in (".reel-studio", path.name, "versions"):
        folder = folder / part
        if folder.is_symlink():
            raise ValueError("Linked version storage is not supported")
        if create:
            folder.mkdir(mode=0o700, exist_ok=True)
    return folder


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or linked file: {path.name}")
    return path.read_bytes()


def _decode(raw):
    # Keep unknown fields and permit safe recovery even when footage is offline.
    data = json.loads(raw)
    if (not isinstance(data, dict) or data.get("version") != 2 or
            not isinstance(data.get("clips"), list) or
            any(not isinstance(clip, dict) for clip in data["clips"])):
        raise ValueError("Expected a Reel Studio v2 project")
    return data


def _write(path, raw):
    with path.open("xb") as file:
        file.write(raw)
        file.flush()
        os.fsync(file.fileno())


def snapshot(project, name, raw=None):
    """Record the exact saved bytes, optionally supplied by the editor under its lock."""
    path = _path(project)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120 or not name.strip().isprintable():
        raise ValueError("Choose a version name with 1 to 120 printable characters")
    if raw is None:
        raw = _read(path)
    data = _decode(raw)
    meta = dict(id=secrets.token_hex(12), name=name.strip(), clips=len(data["clips"]),
                created=datetime.now(timezone.utc).isoformat(timespec="microseconds"))
    history = _history(path, create=True)
    with tempfile.TemporaryDirectory(dir=history) as tmp:
        folder = Path(tmp)/"snapshot"
        folder.mkdir(mode=0o700)
        _write(folder/"project.json", raw)
        _write(folder/"info.json", json.dumps(meta, ensure_ascii=False).encode())
        folder.rename(history/meta["id"])
    return meta


def list_versions(project):
    """List completed versions without reading the full timeline for each."""
    history = _history(_path(project))
    if not history.exists():
        return []
    entries = []
    for folder in history.iterdir():
        if not ID.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
            continue
        try:
            meta = json.loads(_read(folder/"info.json"))
            if (isinstance(meta, dict) and meta.get("id") == folder.name
                    and isinstance(meta.get("created"), str) and isinstance(meta.get("name"), str)
                    and isinstance(meta.get("clips"), int)):
                entries.append(meta)
        except (ValueError, OSError):
            continue  # An unreadable metadata file must not hide intact versions.
    return sorted(entries, key=lambda e: e["created"], reverse=True)


def _version_bytes(path, version_id):
    if not isinstance(version_id, str) or not ID.fullmatch(version_id):
        raise ValueError("Expected a version ID from the version list")
    folder = _history(path)/version_id
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Version not found")
    return _read(folder/"project.json")


def load_version(project, version_id):
    """Read an old timeline for the editor to validate and save."""
    return _decode(_version_bytes(_path(project), version_id))


def restore(project, version_id, out=None):
    """Recover in place with a rollback snapshot or write a fresh independent project."""
    path = _path(project)
    raw = _version_bytes(path, version_id)
    data = _decode(raw)
    if out is not None:
        dest = Path(out).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest = _path(dest)
        if dest.parent != path.parent:
            for clip in data["clips"]:
                if clip.get("path"):
                    clip["path"] = os.path.relpath(path.parent / clip["path"], dest.parent)
            raw = (json.dumps(data, ensure_ascii=False, indent=2)+"\n").encode()
    else:
        dest = path
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staged = Path(tmp)/"project.json"
        _write(staged, raw)
        if out is None and path.exists():
            current = _read(path)
            if raw != current:
                snapshot(path, "Before restore", raw=current)
                if _read(path) != current:
                    raise ValueError("Timeline changed during restore")
                staged.replace(path)
        else:
            os.link(staged, dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "save", "restore"):
        sub = modes.add_parser(action)
        sub.add_argument("project", type=Path)
        if action == "save":
            sub.add_argument("--name", required=True)
        elif action == "restore":
            sub.add_argument("id")
            sub.add_argument("-o", "--out", type=Path, help="Recover to an unused JSON path")
    args = parser.parse_args()
    try:
        if args.action == "list":
            result = list_versions(args.project)
        elif args.action == "save":
            result = snapshot(args.project, args.name)
        else:
            result = {"project": str(restore(args.project, args.id, args.out))}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
