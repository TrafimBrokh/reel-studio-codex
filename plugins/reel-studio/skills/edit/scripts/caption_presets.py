"""Manage reusable local styles and restyle a batch of Reel Studio projects."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile

import karaoke
from project import validate


BUILTINS = {
    "mint": karaoke.DEFAULT,
    "amber": dict(highlight="#FFCC33", color="#FFF8E6", stroke="#23180B", group=3, size=.085),
    "poster": dict(highlight="#FF4864", uppercase=True, group=2, size=.105, y=.59),
    "ice": dict(highlight="#95DDFF", color="#F1F5FF", stroke="#152240", group=5, size=.059, y=.76),
    "solo": dict(highlight="#EDFC73", uppercase=True, group=1, size=.13, y=.63),
}


def filename(library, name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", name):
        raise ValueError("Use lowercase letters, digits, hyphens and underscores for preset names")
    return library/(name+".json")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def get(library, name):
    if name in BUILTINS:
        return karaoke.style(BUILTINS[name])
    path = filename(library, name)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"No saved preset named {name}")
    return karaoke.style(read(path))


def store(library, name, values):
    path = filename(library, name)
    if name in BUILTINS:
        raise ValueError("Choose a new name to preserve built-in presets")
    if library.is_symlink():
        raise ValueError("Choose a library directory that is not a symlink")
    settings = karaoke.style(values)
    library.mkdir(parents=True, exist_ok=True)
    karaoke.save(path, settings)
    return path


def native(data, root, target, settings, track):
    parsed = validate(data, root)
    size = round(min(parsed["width"], parsed["height"])*settings["size"])
    count = 0
    for raw, clip in zip(data["clips"], parsed["clips"]):
        if clip.get("path"):
            raw["path"] = os.path.relpath(clip["path"], target)
        if not clip.get("caption") or (track is not None and clip["track"] != track):
            continue
        dy = settings["y"] - clip["y"]
        raw.update(y=settings["y"], color=settings["color"], fontSize=max(1,size))
        for key in raw.get("keyframes", []):
            if "y" in key:
                key["y"] += dy
        if settings["uppercase"]:
            raw["text"] = raw["text"].upper()
        count += 1
    if not count:
        raise ValueError("No matching caption clips. Mark text clips with caption=true.")
    target.mkdir()
    validate(data, target)
    karaoke.save(target/"project.json", data)
    karaoke.save(target/"style.json", settings)


def apply(projects, out, settings, track=None, font=None):
    """Build the whole batch in a sibling folder so partial failures leave no result."""
    out = out.expanduser()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a new output directory: {out}")
    out = out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    settings = karaoke.style(settings)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        # Stage at the final depth to keep all relative media paths valid.
        batch = Path(temp)
        for index, project in enumerate(projects, 1):
            project = project.expanduser().resolve(strict=True)
            data = read(project)
            dest = batch/f"{index:03}"
            if any(c.get("karaoke") for c in data["clips"]):
                if track is not None or any(c.get("caption") for c in data["clips"]):
                    raise ValueError("Use a separate project for karaoke and native caption tracks")
                words = read(project.with_name("words.json"))
                karaoke.build(project, words, dest, settings=settings, font=font, replace=True)
            else:
                native(data, project.parent, dest, settings, track)
        batch.rename(out)
    return sorted(out.glob("*/project.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=Path("caption-styles"))
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("list")
    modes.add_parser("show").add_argument("name")
    save = modes.add_parser("save")
    save.add_argument("name")
    sources = save.add_mutually_exclusive_group()
    sources.add_argument("--base", default="mint")
    sources.add_argument("--style", type=Path, help="Import a style.json file")
    for field in ("color", "stroke", "highlight"):
        save.add_argument("--"+field)
    save.add_argument("--size", type=float)
    save.add_argument("--group", type=int)
    save.add_argument("--y", type=float)
    save.add_argument("--uppercase", action=argparse.BooleanOptionalAction)
    batch = modes.add_parser("apply")
    batch.add_argument("name")
    batch.add_argument("projects", nargs="+", type=Path)
    batch.add_argument("--out", "-o", type=Path, required=True)
    batch.add_argument("--track", type=int, help="Filter native caption tracks by zero-based index")
    batch.add_argument("--font", type=Path, help="Local karaoke font")
    args = parser.parse_args()
    library = args.library.expanduser()
    try:
        if args.action == "list":
            names = set(BUILTINS) | {f.stem for f in library.glob("*.json")}
            for name in sorted(names):
                print(name, json.dumps(get(library, name)))
        elif args.action == "show":
            print(json.dumps(get(library, args.name), indent=2))
        elif args.action == "save":
            values = karaoke.style(read(args.style)) if args.style else get(library, args.base)
            values.update({k: v for k,v in vars(args).items() if k in karaoke.DEFAULT and v is not None})
            print(store(library, args.name, values))
        else:
            for path in apply(args.projects, args.out, get(library, args.name), args.track, args.font):
                print(path)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
