"""Index explicitly approved local audio and rank it against an editing brief."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

import project

MAX_JSON = 16 * 1024**2


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON fields can make paths or approvals ambiguous")
    return fields


def _check_path(path):
    # macOS has system aliases immediately under the filesystem root.
    if path.is_symlink() or any(parent.is_symlink() for parent in path.absolute().parents
                                if len(parent.parts) > 2):
        raise ValueError("Choose a local path without symlinks")


def _read(source):
    source = source.expanduser()
    _check_path(source)
    if not source.is_file() or source.stat().st_size > MAX_JSON:
        raise ValueError("Supply a local JSON file up to 16 MiB")
    return json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)


def _write(out, name, data):
    raw = (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
    if len(raw) > MAX_JSON:
        raise ValueError("Split the track list so the output fits in 16 MiB")
    out = out.expanduser()
    _check_path(out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    path = out / name
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
        file.write(raw)
    return path


def _labels(values, field):
    if not isinstance(values, (list, tuple)) or len(values) > 100:
        raise ValueError(f"Expected a list of up to 100 {field}")
    return [project.string(v, 120, field).strip() for v in values]


def _approved(rows):
    """Check all opt-ins before opening any media. Discard unknown metadata."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("Provide a non-empty list of approved tracks")
    tracks = []
    for item in rows:
        if not isinstance(item, dict) or item.get("licensed") is not True:
            raise ValueError("Every track requires explicit licensed: true approval")
        tracks.append(dict(path=project.string(item.get("path"), 4096, "path"),
                           title=project.string(item.get("title"), 300, "title").strip(),
                           moods=_labels(item.get("moods"), "moods"),
                           tags=_labels(item.get("tags"), "tags"),
                           energy=project.number(item.get("energy"), 0, 1, "energy"),
                           licensed=True))
    return tracks


def _inspect(path, saved=None):
    _check_path(path)
    if project.MEDIA.get(path.suffix.lower()[1:]) != "audio" or not path.is_file():
        raise ValueError("Expected a regular local audio file")
    path = path.resolve(strict=True)
    if saved is not None and saved["path"] != str(path):
        raise ValueError("Indexed path is no longer canonical")
    before = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            digest.update(chunk)
    if saved is not None and digest.hexdigest() != saved.get("sha256"):
        raise ValueError("SHA-256 mismatch")
    media = project.media_info(path)
    if media["kind"] != "audio" or not media["audio"] or media["width"] or media["height"]:
        raise ValueError("Only audio tracks without video are supported")
    if saved is not None and (type(saved.get("duration")) not in (int, float)
                              or saved["duration"] != media["duration"]):
        raise ValueError("Duration mismatch")
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_ctime_ns, before.st_size) != (
            after.st_dev, after.st_ino, after.st_ctime_ns, after.st_size):
        raise ValueError("Track changed while checking it")
    return dict(path=str(path), sha256=digest.hexdigest(), duration=media["duration"])


def index(manifest: Path, out: Path) -> Path:
    """Store metadata and file fingerprints only. Rights are caller-attested."""
    tracks = _approved(_read(manifest))
    base = manifest.expanduser().resolve(strict=True).parent
    seen = set()
    for track in tracks:
        track.update(_inspect(base / track["path"]))
        if track["path"] in seen:
            raise ValueError("List each audio path only once")
        seen.add(track["path"])
    return _write(out, "music-library.json", dict(version=1, tracks=tracks))


def _tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    return set(re.findall(r"[^\W_]+", text))


def _rank(track, topic, moods, energy):
    """Normalise the weighted mean over just the criteria actually supplied."""
    labels = _tokens(" ".join(track["moods"]))
    hits = topic & (labels | _tokens(" ".join([track["title"], *track["tags"]])))
    matched = moods & labels
    score, weight = 3 * len(hits) / len(topic), 3
    if moods:
        score += 4 * len(matched) / len(moods)
        weight += 4
    if energy is not None:
        score += 2 * (1 - abs(track["energy"] - energy))
        weight += 2
    return dict(track, score=round(100 * score / weight, 3),
                matched_topic=sorted(hits), matched_moods=sorted(matched))


def suggest(library: Path, topic: str, out: Path, *, moods=(), energy=None, duration=0, limit=5) -> Path:
    """Recheck every track before ranking. Never loop a short track to fit."""
    project.number(duration, 0, 86400, "duration")
    project.integer(limit, 1, 100, "limit")
    if energy is not None:
        project.number(energy, 0, 1, "energy")
    terms = _tokens(project.string(topic, 4096, "topic"))
    wanted = _tokens(" ".join(_labels(moods, "moods")))
    if not terms or (moods and not wanted):
        raise ValueError("Provide words for the topic and requested moods")
    saved = _read(library)
    if not isinstance(saved, dict) or saved.get("version") != 1:
        raise ValueError("Use a music-library.json made by the index command")
    rows = saved.get("tracks")
    matches, stale = [], []
    for track, row in zip(_approved(rows), rows):
        try:
            path = Path(track["path"])
            if not path.is_absolute():
                raise ValueError("Missing absolute library path")
            track.update(_inspect(path, row))
        except (OSError, RuntimeError, ValueError) as error:
            stale.append(dict(path=track["path"], title=track["title"], reason=str(error)))
            continue
        if track["duration"] >= duration:
            matches.append(_rank(track, terms, wanted, energy))
    matches.sort(key=lambda t: (-t["score"], t["title"].casefold(), t["path"]))
    return _write(out, "music-suggestions.json", dict(matches=matches[:limit], stale=stale))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("index", help="Index only local tracks with licensed: true")
    build.add_argument("manifest", type=Path)
    find = commands.add_parser("suggest", help="Check fingerprints and rank local tracks")
    find.add_argument("library", type=Path)
    find.add_argument("--topic", required=True)
    find.add_argument("--mood", action="append", default=[], dest="moods")
    find.add_argument("--energy", type=float, help="Desired energy from 0 to 1")
    find.add_argument("--duration", type=float, default=0, help="Minimum length in seconds")
    find.add_argument("--limit", type=int, default=5)
    for command in (build, find):
        command.add_argument("-o", "--out", required=True, type=Path, help="New private folder")
    args = vars(parser.parse_args())
    command = args.pop("command")
    try:
        print(index(**args) if command == "index" else suggest(**args))
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
