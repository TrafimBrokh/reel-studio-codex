"""Learn a local channel style from accepted Reel Studio edits and reuse it on a copy."""
import argparse
from collections import Counter
from contextlib import contextmanager, closing
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from statistics import median
import tempfile

from project import media_info, portable, string, validate

LIMIT = 50
LIBRARY = Path.home() / ".local/share/reel-studio/styles"
NUMERIC = ("shotSeconds", "captionSize", "titleSize", "captionY")


def fingerprint(data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def common(values):
    # Counter breaks ties by first occurrence. Prefer the latest observation.
    if isinstance(values[0], dict):
        return dict(common([tuple(sorted(item.items())) for item in values]))
    return Counter(reversed(values)).most_common(1)[0][0]


def layers(project, normalized):
    """Select the lowest visible picture track and distinguish native text roles."""
    pictures, titles, captions = [], [], []
    for raw, clip in zip(project["clips"], normalized["clips"]):
        state = normalized.get("trackSettings", {}).get(str(clip["track"]), {})
        if state.get("hidden") or any(raw.get(k) for k in ("brandOverlay", "karaoke", "adjustmentCache")):
            continue
        if not clip["opacity"] and not any(k.get("opacity") for k in clip["keyframes"]):
            continue
        if clip["kind"] in ("video", "image"):
            pictures.append(clip)
        elif clip["kind"] == "text":
            (captions if clip.get("caption") else titles).append(clip)
    base = min((c["track"] for c in pictures), default=None)
    return {"picture": [c for c in pictures if c["track"] == base],
            "title": titles, "caption": captions}


def sample(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    return sample_project(raw, validate(raw, path.parent))


def sample_project(raw, data):
    """Measure an accepted timeline using its validated, normalized clips."""
    roles = layers(raw, data)
    if not any(roles.values()):
        raise ValueError("No visible pictures or native text to learn from")
    style = {"background": data["background"].upper()}
    shots = roles["picture"]
    if shots:
        style["shotSeconds"] = median(c["duration"] for c in shots)
        for key in ("effect", "fit"):
            style[key] = common([c[key] for c in shots])
    for role in ("title", "caption"):
        items = roles[role]
        if items:
            faces = [c["titleStyle"] for c in items if "titleStyle" in c]
            if faces:
                style[role + "Style"] = common(faces)
            style[role + "Color"] = common([c["color"].upper() for c in items])
            style[role + "Size"] = median(c["fontSize"] for c in items) / min(data["width"], data["height"])
    if roles["caption"]:
        style["captionY"] = median(c["y"] for c in roles["caption"])
    return dict(id=fingerprint(data), learned=datetime.now(timezone.utc).isoformat(), style=style)


def summarize(history):
    styles = [entry["style"] for entry in history]
    result = {}
    for key in sorted({key for style in styles for key in style}):
        values = [style[key] for style in styles if key in style]
        result[key] = median(values) if key in NUMERIC else common(values)
    return result


def creators(values):
    """Normalize favourite creator handles for local watchlist matching."""
    if not isinstance(values, list) or len(values) > 50:
        raise ValueError("Choose up to 50 creator handles")
    result = []
    for value in values:
        if not isinstance(value, str) or not re.fullmatch(r"@?[A-Za-z0-9._]{1,30}", value):
            raise ValueError("Expected creator handles such as @studio")
        handle = "@" + value.lstrip("@").lower()
        if handle not in result:
            result.append(handle)
    return result


def recent(history):
    """Compare against the previous observation of each field, even across sparse edits."""
    previous, changes = {}, []
    for entry in history:
        style = entry["style"]
        delta = {key: [previous[key], value] for key, value in style.items()
                 if key in previous and previous[key] != value}
        if delta:
            changes.append(dict(learned=entry["learned"], changes=delta))
        previous.update(style)
    return changes[-5:][::-1]


@contextmanager
def library_lock(directory):
    if directory.is_symlink() or (directory / ".lock").is_symlink():
        raise ValueError("Linked style libraries are unsupported")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def profile_path(directory, channel):
    path = directory / (fingerprint(channel) + ".json")
    if path.is_symlink():
        raise ValueError("Linked profiles are unsupported")
    return path


def read_profile(directory, channel):
    path = profile_path(directory, channel)
    if not path.exists():
        return dict(version=1, history=[])
    profile = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(profile, dict) or profile.get("version") != 1
            or not isinstance(profile.get("history"), list)
            or not isinstance(profile.get("projects", {}), dict)
            or profile.get("channel", channel) != channel):
        raise ValueError("Invalid style profile")
    return profile


def write_profile(directory, channel, profile):
    """Write under the library lock so editor preferences survive CLI learning."""
    path = profile_path(directory, channel)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        staged = Path(tmp) / "profile.json"
        with staged.open("x", encoding="utf-8") as file:
            os.fchmod(file.fileno(), 0o600)
            json.dump(dict(profile, channel=channel), file, indent=2, allow_nan=False)
        staged.replace(path)


def remember(profile, additions):
    history = profile["history"]
    known = {row["id"] for row in history}
    for entry in additions:
        if entry["id"] not in known:
            history.append(entry)
            known.add(entry["id"])
    profile["history"] = history[-LIMIT:]
    summarize(profile["history"])


def update_profile(directory, channel, additions=(), reset=False, favourites=None):
    if not additions and favourites is None and not directory.exists():
        return dict(version=1, history=[])
    with library_lock(directory):
        if reset:
            profile_path(directory, channel).unlink(missing_ok=True)
            return dict(version=1, history=[])
        profile = read_profile(directory, channel)
        if favourites is not None:
            profile["creators"] = creators(favourites)
        if additions:
            remember(profile, additions)
        if additions or favourites is not None:
            write_profile(directory, channel, profile)
        return profile


def memory(directory, channel, additions=(), reset=False):
    return update_profile(directory, channel, additions, reset)["history"]


def recommend(path, favourites):
    """Add channel preferences for this query without changing the watchlist."""
    import trends
    if path.is_symlink():
        raise ValueError("Choose a local watchlist")
    uri = path.expanduser().resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TEMP TABLE interests AS SELECT term FROM main.interests")
        db.executemany("INSERT INTO temp.interests VALUES (?)", [(key,) for key in favourites])
        return trends.recommend(db, datetime.now(timezone.utc).timestamp())


def pace(project, data, shots, style):
    error = "Pacing needs a contiguous, silent picture track without markers, fades or animation"
    if "shotSeconds" not in style:
        raise ValueError("Learn a timeline with pictures before applying pace")
    if project.get("markers") or len(shots) != len(data["clips"]):
        raise ValueError(error)
    fps = data["fps"]
    limit = max(1, int(style["shotSeconds"] * fps + .5))
    index = {c["id"]: c for c in project["clips"]}
    before = after = 0
    for shot in sorted(shots, key=lambda clip: clip["at"]):
        if (round(shot["at"] * fps) != before or shot["keyframes"] or shot["fadeIn"] or shot["fadeOut"]
                or (shot["kind"] == "video" and shot["volume"] and media_info(shot["path"])["audio"])):
            raise ValueError(error)
        frames = round(shot["duration"] * fps)
        kept = min(frames, limit)
        index[shot["id"]].update(at=after / fps, duration=kept / fps)
        before += frames
        after += kept


def styled(project, data, style, use_pace=False, locked=()):
    """Style a copy, keeping editor asset paths and any unknown clip metadata."""
    if not style:
        raise ValueError("Learn an accepted edit for this channel first")
    roles = layers(project, data)
    result = deepcopy(project)
    result["background"] = style["background"]
    by_id = {c["id"]: c for c in result["clips"]}
    for clip in roles["picture"]:
        if clip["track"] in locked:
            continue
        for key in ("effect", "fit"):
            if key in style:
                by_id[clip["id"]][key] = style[key]
    short_edge = min(data["width"], data["height"])
    for role in ("title", "caption"):
        if role + "Color" in style:
            for clip in roles[role]:
                if clip["track"] in locked:
                    continue
                target = by_id[clip["id"]]
                size = round(short_edge * style[role + "Size"])
                target.update(color=style[role + "Color"], fontSize=max(1, min(1200, size)))
                if role + "Style" in style:
                    target["titleStyle"] = dict(style[role + "Style"])
                if role == "caption" and not any("y" in k for k in clip["keyframes"]):
                    target["y"] = style["captionY"]
    if use_pace:
        if any(c["track"] in locked for c in roles["picture"]):
            raise ValueError("Unlock the picture track before changing pace")
        pace(result, data, roles["picture"], style)
    return result


def apply(source, output, style, use_pace):
    if output.suffix.lower() != ".json":
        raise ValueError("Choose a fresh .json output")
    project = json.loads(source.read_text(encoding="utf-8"))
    data = validate(project, source.parent)
    result = styled(project, data, style, use_pace)
    for clip, normalized in zip(result["clips"], data["clips"]):
        if "path" in normalized:
            clip["path"] = normalized["path"]
    validate(result, source.parent)
    result = portable(result, output.parent)
    text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as file:
        file.write(text + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=LIBRARY)
    modes = parser.add_subparsers(dest="action", required=True)
    for action in ("learn", "inspect", "history", "apply", "creators", "recommend", "reset"):
        sub = modes.add_parser(action)
        sub.add_argument("--channel", required=True)
        if action == "learn":
            sub.add_argument("projects", nargs="+", type=Path, help="Accepted timelines, oldest first")
        if action == "apply":
            sub.add_argument("project", type=Path)
            sub.add_argument("--out", "-o", type=Path, required=True)
            sub.add_argument("--pace", action="store_true", help="Trim long shots in a silent sequence")
        if action == "creators":
            sub.add_argument("handles", nargs="*", help="Replace favourite @handles, empty to clear")
        if action == "recommend":
            sub.add_argument("--db", type=Path, required=True, help="Existing local trends watchlist")
        if action == "reset":
            sub.add_argument("--yes", required=True, action="store_true", help="Delete this channel profile")
    args = parser.parse_args()
    try:
        channel = string(args.channel.strip(), 128, "channel")
        additions = [sample(p.expanduser().resolve(strict=True)) for p in getattr(args, "projects", [])]
        profile = update_profile(args.library.expanduser(), channel, additions,
                                 args.action == "reset", getattr(args, "handles", None))
        history = profile["history"]
        style = summarize(history)
        favourites = creators(profile.get("creators", []))
        report = dict(channel=channel, samples=len(history), style=style,
                      creators=favourites, recent=recent(history))
        if args.action == "recommend":
            report["watchlist"] = recommend(args.db, favourites)
        if args.action == "history":
            report["history"] = history[::-1]
        if args.action == "apply":
            output = args.out.expanduser()
            apply(args.project.expanduser().resolve(strict=True), output, style, args.pace)
            report["output"] = str(output.resolve())
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, ArithmeticError, AttributeError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
