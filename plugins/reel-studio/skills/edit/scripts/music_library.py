"""Index explicitly approved local audio and rank it against an editing brief."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import project
from music_feel_terms import query_terms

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


def _approved(rows, *, analyze=False):
    """Check all opt-ins before opening any media. Discard unknown metadata."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("Provide a non-empty list of approved tracks")
    tracks = []
    for item in rows:
        if not isinstance(item, dict) or item.get("licensed") is not True:
            raise ValueError("Every track requires explicit licensed: true approval")
        moods = _labels(item.get("moods", [] if analyze else None), "moods")
        tags = _labels(item.get("tags", [] if analyze else None), "tags")
        if analyze and any(not label.isprintable() or not query_terms(label) for label in moods + tags):
            raise ValueError("Use printable words for mood and tag labels")
        energy = None
        if "energy" in item or not analyze:
            energy = project.number(item.get("energy"), 0, 1, "energy")
        tracks.append(dict(path=project.string(item.get("path"), 4096, "path"),
                           title=project.string(item.get("title"), 300, "title").strip(),
                           moods=moods, tags=tags, energy=energy, licensed=True))
    return tracks


def _inspect(path, saved=None, *, analyze=False):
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
    result = dict(path=str(path), sha256=digest.hexdigest(), duration=media["duration"])
    if analyze:
        from music_feel import analyze_track
        result["analysis"] = analyze_track(path, media["duration"])
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_ctime_ns, before.st_size) != (
            after.st_dev, after.st_ino, after.st_ctime_ns, after.st_size):
        raise ValueError("Track changed while checking it")
    return result


def index(manifest: Path, out: Path, *, analyze=False) -> Path:
    """Store metadata and optional acoustic estimates. Rights are caller-attested."""
    if not isinstance(analyze, bool):
        raise ValueError("Analysis requires a boolean opt-in")
    tracks = _approved(_read(manifest), analyze=analyze)
    base = manifest.expanduser().resolve(strict=True).parent
    seen = set()
    for track in tracks:
        track.update(_inspect(base / track["path"], analyze=analyze))
        if analyze:
            track["sources"] = dict(moods="manual" if track["moods"] else "analysis",
                                    energy="manual" if track["energy"] is not None else "analysis")
            for key, source in track["sources"].items():
                if source == "analysis":
                    track[key] = track["analysis"][key]
        if track["path"] in seen:
            raise ValueError("List each audio path only once")
        seen.add(track["path"])
    return _write(out, "music-library.json", dict(version=1, tracks=tracks))


def _terms(values):
    return {word: mood for value in values for word, mood in query_terms(value).items()}


def _rank(track, topic, moods, energy):
    """Normalise the weighted mean over just the criteria actually supplied."""
    labels = _terms(track["moods"])
    kinds = set(labels.values()) - {None}
    sources = track.get("sources", {})
    confidence = track.get("analysis", {}).get("confidence", 1)
    mood_weight = confidence if sources.get("moods") == "analysis" else 1
    energy_weight = confidence if sources.get("energy") == "analysis" else 1

    def mood_hits(tokens):
        return {term for term, mood in tokens.items() if term in labels or mood in kinds}

    literal = topic.keys() & _terms([track["title"], *track["tags"]]).keys()
    inferred = mood_hits(topic) - literal
    hits = literal | inferred
    matched = mood_hits(moods)
    score, weight = 3 * (len(literal) + mood_weight * len(inferred)) / len(topic), 3
    if moods:
        score += 4 * mood_weight * len(matched) / len(moods)
        weight += 4
    if energy is not None:
        score += 2 * energy_weight * (1 - abs(track["energy"] - energy))
        weight += 2
    return dict(track, score=round(100 * score / weight, 3),
                matched_topic=sorted(hits), matched_moods=sorted(matched))


def suggest(library: Path, topic: str, out: Path, *, moods=(), energy=None, duration=0, limit=5) -> Path:
    """Recheck every track before ranking. Never loop a short track to fit."""
    project.number(duration, 0, 86400, "duration")
    project.integer(limit, 1, 100, "limit")
    if energy is not None:
        project.number(energy, 0, 1, "energy")
    terms = query_terms(project.string(topic, 4096, "topic"))
    wanted = _terms(_labels(moods, "moods"))
    if not terms or (moods and not wanted):
        raise ValueError("Provide words for the topic and requested moods")
    saved = _read(library)
    if not isinstance(saved, dict) or type(saved.get("version")) is not int or saved["version"] != 1:
        raise ValueError("Use a music-library.json made by the index command")
    rows = saved.get("tracks")
    matches, stale = [], []
    for track, row in zip(_approved(rows), rows):
        try:
            path = Path(track["path"])
            if not path.is_absolute():
                raise ValueError("Missing absolute library path")
            track.update(_inspect(path, row))
            if "analysis" in row or "sources" in row:
                from music_feel import read_analysis
                track.update(read_analysis(row))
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
    build.add_argument("--analyze", action="store_true",
                       help="Measure the first 90 s locally and fill missing mood and energy")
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
