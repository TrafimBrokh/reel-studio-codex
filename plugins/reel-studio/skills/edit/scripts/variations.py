"""Build editable A/B timelines with different hooks, endings, takes and titles."""
import argparse
import copy
import itertools
import json
import math
import os
import tempfile
from pathlib import Path

from project import media_info, validate


def _unique(clips, stem):
    ids = {c["id"] for c in clips}
    return next(name for name in (f"{stem}-{i}" for i in itertools.count(1)) if name not in ids)


def _end_frame(clips, fps):
    return max((round(c["at"] * fps) + round(c["duration"] * fps) for c in clips), default=0)


def _variation(base, spec, root, seconds):
    fields = {"name", "hook", "ending", "replace", "remove", "intro", "outro"}
    if not isinstance(spec, dict) or set(spec) - fields:
        raise ValueError(f"Expected a variation with fields from {sorted(fields)}")
    if not isinstance(spec.get("name"), str) or not spec["name"].strip():
        raise ValueError("Each variation needs a name")
    data = copy.deepcopy(base)
    data["name"] = spec["name"].strip()
    fps = data.get("fps", 30)
    clips = data["clips"]
    remove, replace = spec.get("remove", []), spec.get("replace", {})
    if not isinstance(remove, list) or not isinstance(replace, dict):
        raise ValueError("Use an ID list for remove and a text map for replace")
    if set(remove) - {c["id"] for c in clips}:
        raise ValueError("Unknown clip ID in remove")
    clips[:] = [c for c in clips if c["id"] not in remove]
    if set(replace) - {c["id"] for c in clips if c["kind"] == "text"}:
        raise ValueError("Only retained text clips can be replaced")
    for clip in clips:
        if clip["id"] in replace:
            clip["text"] = replace[clip["id"]]

    for role in ("intro", "outro"):
        if role not in spec:
            continue
        path = root / spec[role]
        info = media_info(path)
        if info["kind"] not in ("video", "image"):
            raise ValueError("Use a video or image for an intro or outro")
        frames = max(1, round((info["duration"] if info["kind"] == "video" else seconds) * fps))
        at = 0 if role == "intro" else _end_frame(clips, fps)
        if role == "intro":
            for clip in clips:
                clip["at"] = (round(clip["at"] * fps) + frames) / fps
            for marker in data.get("markers", []):
                if isinstance(marker, dict) and "at" in marker:
                    marker["at"] += frames / fps
        clips.append(dict(id=_unique(clips, role), kind=info["kind"], track=0, fit="contain",
                          at=at / fps, duration=frames / fps, path=str(path)))

    titles = [role for role in ("hook", "ending") if role in spec]
    total = _end_frame(clips, fps)
    if titles:
        frames = min(max(1, round(seconds * fps)), total // len(titles))
        if frames == 0:
            raise ValueError("Need at least one frame per title")
        track = min(31, max(c["track"] for c in clips) + 1)
        size = round(min(data.get("width", 1080), data.get("height", 1920)) * .07)
        for role in titles:
            start = 0 if role == "hook" else total - frames
            clips.append(dict(id=_unique(clips, role), kind="text", text=spec[role], track=track,
                              at=start / fps, duration=frames / fps, fontSize=size,
                              y=.23 if role == "hook" else .45))
    validate(data, root)
    return data


def build(project, specs, out, seconds=2.0):
    """Create a fresh folder atomically. Names are display labels, never filenames."""
    project = Path(project).expanduser().resolve(strict=True)
    root = project.parent
    out = Path(out).expanduser()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a new variations folder")
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Use a positive title duration")
    if not isinstance(specs, list) or not specs:
        raise ValueError("Supply at least one variation")
    base = json.loads(project.read_bytes())
    validate(base, root, allow_empty=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out = out.parent.resolve() / out.name
    manifest, names = [], set()
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)/"variations"
        folder.mkdir()
        for index, spec in enumerate(specs, start=1):
            data = _variation(base, spec, root, seconds)
            if data["name"] in names:
                raise ValueError("Use a distinct name per variation")
            names.add(data["name"])
            for clip in data["clips"]:
                if clip.get("path"):
                    clip["path"] = os.path.relpath(root / clip["path"], out)
            filename = f"{index:02}.json"
            (folder/filename).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n",
                                         encoding="utf-8")
            fps = data.get("fps", 30)
            manifest.append(dict(name=data["name"], project=filename,
                                 seconds=_end_frame(data["clips"], fps) / fps))
        (folder/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n",
                                           encoding="utf-8")
        folder.rename(out)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", "-o", type=Path, required=True, help="New folder for all options")
    parser.add_argument("--spec", type=Path, help="JSON array with named alternatives")
    parser.add_argument("--hook", action="append", help="Opening title, repeat for more variations")
    parser.add_argument("--ending", action="append", help="Closing title, repeat for more variations")
    parser.add_argument("--seconds", type=float, default=2.0, help="Title and still card length")
    args = parser.parse_args()
    if bool(args.spec) == bool(args.hook or args.ending):
        parser.error("Choose either --spec or one or more --hook / --ending options")
    try:
        if args.spec:
            specs = json.loads(args.spec.read_bytes())
        else:
            specs = []
            for hook, ending in itertools.product(args.hook or [None], args.ending or [None]):
                spec = {"name": f"Variation {len(specs)+1:02}"}
                if hook is not None:
                    spec["hook"] = hook
                if ending is not None:
                    spec["ending"] = ending
                specs.append(spec)
        print(json.dumps(build(args.project, specs, args.out, args.seconds), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
