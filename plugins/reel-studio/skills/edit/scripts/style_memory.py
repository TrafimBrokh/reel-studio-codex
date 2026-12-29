"""Learn a local channel style from accepted Reel Studio edits and reuse it on a copy."""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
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
    data = validate(raw, path.parent)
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


def memory(directory, channel, additions=(), reset=False):
    """Serialize updates and publish only complete profiles. No source files are copied."""
    path = directory / (fingerprint(channel) + ".json")
    if not additions and not directory.exists():
        return []
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.is_symlink():
            raise ValueError("Linked profiles are unsupported")
        if reset:
            path.unlink(missing_ok=True)
            return []
        history = []
        if path.exists():
            profile = json.loads(path.read_text(encoding="utf-8"))
            history = profile["history"]
            if profile.get("version") != 1 or not isinstance(history, list):
                raise ValueError("Invalid style profile")
        if additions:
            known = {row["id"] for row in history}
            for entry in additions:
                if entry["id"] not in known:
                    history.append(entry)
                    known.add(entry["id"])
            history = history[-LIMIT:]
            summarize(history)
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                staged = Path(tmp) / "profile.json"
                with staged.open("x", encoding="utf-8") as file:
                    os.fchmod(file.fileno(), 0o600)
                    json.dump(dict(version=1, history=history), file, indent=2, allow_nan=False)
                staged.replace(path)
        return history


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


def apply(source, output, style, use_pace):
    if not style:
        raise ValueError("Learn an accepted edit for this channel first")
    if output.suffix.lower() != ".json":
        raise ValueError("Choose a fresh .json output")
    project = json.loads(source.read_text(encoding="utf-8"))
    data = validate(project, source.parent)
    roles = layers(project, data)
    result = deepcopy(project)
    result["background"] = style["background"]
    by_id = {c["id"]: c for c in result["clips"]}
    for clip in data["clips"]:
        if "path" in clip:
            by_id[clip["id"]]["path"] = clip["path"]
    for clip in roles["picture"]:
        for key in ("effect", "fit"):
            if key in style:
                by_id[clip["id"]][key] = style[key]
    short_edge = min(data["width"], data["height"])
    for role in ("title", "caption"):
        if role + "Color" in style:
            for clip in roles[role]:
                target = by_id[clip["id"]]
                size = round(short_edge * style[role + "Size"])
                target.update(color=style[role + "Color"], fontSize=max(1, min(1200, size)))
                if role == "caption" and not any("y" in k for k in clip["keyframes"]):
                    target["y"] = style["captionY"]
    if use_pace:
        pace(result, data, roles["picture"], style)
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
    for action in ("learn", "inspect", "history", "apply", "reset"):
        sub = modes.add_parser(action)
        sub.add_argument("--channel", required=True)
        if action == "learn":
            sub.add_argument("projects", nargs="+", type=Path, help="Accepted timelines, oldest first")
        if action == "apply":
            sub.add_argument("project", type=Path)
            sub.add_argument("--out", "-o", type=Path, required=True)
            sub.add_argument("--pace", action="store_true", help="Trim long shots in a silent sequence")
        if action == "reset":
            sub.add_argument("--yes", required=True, action="store_true", help="Delete this channel profile")
    args = parser.parse_args()
    try:
        channel = string(args.channel.strip(), 128, "channel")
        additions = [sample(p.expanduser().resolve(strict=True)) for p in getattr(args, "projects", [])]
        history = memory(args.library.expanduser(), channel, additions, args.action == "reset")
        style = summarize(history)
        report = dict(channel=channel, samples=len(history), style=style)
        if args.action == "history":
            report["history"] = history[::-1]
        if args.action == "apply":
            output = args.out.expanduser()
            apply(args.project.expanduser().resolve(strict=True), output, style, args.pace)
            report["output"] = str(output.resolve())
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, AttributeError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
