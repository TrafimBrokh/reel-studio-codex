"""Save reusable timeline motion or standalone Remotion layers in a local library."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import motion
from project import BOUNDS, color, frames, integer, normalize_clip, number, snap_clip, validate

LIBRARY = Path.home() / ".local/share/reel-studio/motion-presets"
NAME = re.compile(r"[\w-]{1,63}")
TRANSFORMS = ("x", "y", "scale", "rotation", "opacity")
OTHER_CHANNELS = tuple(k for k in BOUNDS if k not in TRANSFORMS)
FIELDS = (*TRANSFORMS, "fadeIn", "fadeOut", "keyframes")


def path_for(library, name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Use 1–63 letters, digits, underscores or dashes for a preset name")
    if library.is_symlink():
        raise ValueError("Choose a library directory that is not a symlink")
    return library / (name + ".json")


def read(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular file at {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load(library, name):
    preset = read(path_for(library, name))
    if preset.get("version") != 1 or preset.get("kind") not in ("native", "remotion"):
        raise ValueError("Expected a motion preset v1")
    return preset


def listing(library, kind=None):
    if library.is_symlink():
        raise ValueError("Choose a library directory that is not a symlink")
    for path in sorted(library.glob("*.json")):
        try:
            preset = load(library, path.stem)
        except (ValueError, AttributeError, OSError):
            continue
        if not kind or kind == preset["kind"]:
            yield path.stem, preset["kind"]


def save(library, name, preset):
    path = path_for(library, name)
    payload = json.dumps(preset, ensure_ascii=False, indent=2, allow_nan=False)
    library.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(payload + "\n")
    return path


def visual(project, uid):
    clip = next((c for c in project["clips"] if c["id"] == uid), None)
    if not clip or clip["kind"] not in ("video", "image", "text"):
        raise ValueError("Select one video, image or text clip")
    return clip


def _channels(clip, fields):
    for point in clip.get("keyframes", []):
        values = {k: point[k] for k in fields if k in point}
        if values:
            yield dict(t=point["t"], **values)


def capture(normalized, uid):
    clip = visual(normalized, uid)
    data = {key: clip[key] for key in (*FIELDS, "duration")}
    data["keyframes"] = list(_channels(clip, TRANSFORMS))
    return dict(version=1, kind="native", fps=normalized["fps"], motion=data)


def apply_clip(project, uid, preset, *, text=None, tint=None, at=None, duration=None):
    """Extract only validated transforms. Never restore preset media paths or clip IDs."""
    if preset["kind"] != "native":
        raise ValueError("Select a native timeline preset")
    data = preset["motion"]
    # A dummy text clip validates animation data without opening any supplied media.
    raw = {key: data[key] for key in (*FIELDS, "duration")}
    motion_clip = normalize_clip(dict(raw, kind="text", text="-", id="-", at=0, track=0),
                                 Path("."), integer(preset["fps"], 1, 120, "fps"))
    clip = visual(project, uid)
    fps = project.get("fps", 30)
    _, original_length = snap_clip(clip, fps)
    if at is not None:
        clip["at"] = at
    if duration is not None:
        clip["duration"] = duration
    _, length = snap_clip(clip, fps)
    factor = length / motion_clip["duration"]
    for field in ("fadeIn", "fadeOut"):
        motion_clip[field] *= factor
    # Older presets may contain audio and colour keys. Keep those channels from
    # the destination and merge coincident keys for the editor.
    points = {}
    for source, fields, ratio in ((motion_clip, TRANSFORMS, factor),
                                  (clip, OTHER_CHANNELS, length / original_length)):
        for point in _channels(source, fields):
            point["t"] = min(length, point["t"] * ratio)
            points.setdefault(point["t"], {}).update(point)
    motion_clip["keyframes"] = [points[t] for t in sorted(points)]
    clip.update({key: motion_clip[key] for key in FIELDS})
    if text is not None or tint is not None:
        if clip["kind"] != "text":
            raise ValueError("Only a text clip accepts --text or --color")
        if text is not None:
            clip["text"] = text
        if tint is not None:
            clip["color"] = color(tint)
    return clip


def check_layer(props, composition):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,99}", composition):
        raise ValueError("Expected a Remotion composition ID")
    fps = integer(props["fps"], 1, 120, "fps")
    integer(props["frames"], 1, 180 * fps, "frames")


def capture_layer(folder, composition="Motion"):
    folder = folder.expanduser()
    entry = folder / "overlay.jsx"
    if entry.is_symlink() or not entry.is_file():
        raise ValueError("Expected a standalone overlay.jsx")
    props = read(folder / "props.json")
    check_layer(props, composition)
    return dict(version=1, kind="remotion", composition=composition,
                jsx=entry.read_bytes().decode("utf-8"), props=props)


def override(props, pair):
    path, sep, value = pair.partition("=")
    fields = path.split(".")
    if not sep or fields[0] in ("width", "height", "fps", "frames"):
        raise ValueError("Use --set path=value for content and --duration for total length")
    parent = props
    for pos, key in enumerate(fields):
        if isinstance(parent, list) and key.isdecimal():
            key = int(key)
        try:
            previous = parent[key]
        except (TypeError, IndexError, KeyError) as error:
            raise ValueError(f"No such prop: {path}") from error
        if pos == len(fields) - 1:
            if isinstance(previous, str):
                parent[key] = value
            elif type(previous) in (float, int, bool):
                replacement = json.loads(value)
                if (type(previous) is bool and type(replacement) is not bool or
                        type(previous) is not bool and type(replacement) not in (float, int)):
                    raise ValueError(f"Keep the original prop type for {path}")
                parent[key] = replacement
            else:
                raise ValueError("Choose a string, number or boolean prop")
        parent = previous


def layer(preset, project, args):
    props, composition = preset["props"], preset["composition"]
    check_layer(props, composition)
    source = preset["jsx"].encode("utf-8")
    bundled = source == (motion.TEMPLATE / "overlay.jsx").read_bytes()
    if not bundled and args.trust_jsx != hashlib.sha256(source).hexdigest():
        raise ValueError("Inspect custom code and props with show first. Only pass --trust-jsx SHA256 "
                         "for a reviewed, trusted source.")
    for pair in args.set:
        override(props, pair)
    fps = project["fps"]
    seconds = (args.duration if args.duration is not None else props["frames"] / props["fps"])
    count = round(number(seconds, 0, 180, "duration") * fps)
    if not count:
        raise ValueError("Choose at least one frame")
    ratio = count / props["frames"]
    if bundled:
        # Revalidate and rescale every card boundary and list delay using the original compiler.
        items = []
        for card in props["items"]:
            start = integer(card["from"], 0, props["frames"], "from")
            end = start + integer(card["frames"], 1, props["frames"] - start, "frames")
            item = dict(card, at=round(start * ratio) / fps,
                        duration=(round(end * ratio) - round(start * ratio)) / fps)
            if card["kind"] == "list":
                item["rows"] = [dict(row, delay=row["delay"] * ratio / fps) for row in card["rows"]]
            items.append(item)
        offset, props = motion.prepare(project, dict(items=items, accent=props["accent"]))
        for item in props["items"]:
            item["from"] += round(offset * fps)
    props.update(fps=fps, frames=count, width=project["width"], height=project["height"])
    json.dumps(props, allow_nan=False)
    at = frames(number(args.at if args.at is not None else 0, 0, 86400, "at"), fps)
    return at, props, source, composition


def apply(preset, args):
    source = args.project.expanduser().resolve(strict=True)
    project = read(source)
    normalized = validate(project, source.parent, allow_empty=True)
    out = args.out.expanduser().absolute()
    if preset["kind"] == "remotion":
        if args.clip or args.text is not None or args.color is not None:
            raise ValueError("Remotion adds a new layer. Use --set for its props.")
        at, props, jsx, composition = layer(preset, normalized, args)
        motion.attach(source, project, out, at, props, args.test_render,
                      jsx=jsx, composition=composition)
        return
    if args.set or args.trust_jsx or args.test_render:
        raise ValueError("Use --clip with optional --text and --color for native motion")
    apply_clip(project, args.clip, preset, text=args.text, tint=args.color,
               at=args.at, duration=args.duration)
    validate(project, source.parent)
    for clip in project["clips"]:
        if clip.get("path"):
            clip["path"] = os.path.relpath((source.parent / clip["path"]).resolve(), out.resolve())
    out.mkdir(parents=True)
    motion.write_json(project, out / "project.json")
    print(out / "project.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=LIBRARY)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("list")
    show = modes.add_parser("show", help="Inspect props, source and digest without executing JSX")
    store = modes.add_parser("save")
    mode = store.add_mutually_exclusive_group(required=True)
    mode.add_argument("--project", type=Path)
    mode.add_argument("--motion", type=Path, help="Directory with overlay.jsx and props.json")
    store.add_argument("--composition", default="Motion")
    use = modes.add_parser("apply")
    for command in (show, store, use):
        command.add_argument("name")
    for command in (store, use):
        command.add_argument("--clip", help="Native timeline clip ID")
    use.add_argument("project", type=Path)
    use.add_argument("--out", "-o", type=Path, required=True)
    use.add_argument("--at", type=float)
    use.add_argument("--duration", type=float)
    use.add_argument("--text")
    use.add_argument("--color")
    use.add_argument("--set", action="append", default=[], metavar="PROP=VALUE")
    use.add_argument("--trust-jsx", metavar="SHA256")
    use.add_argument("--test-render", action="store_true", help="Non-production tests only")
    args = parser.parse_args()
    library = args.library.expanduser()
    try:
        if args.action == "list":
            for name, kind in listing(library):
                print(name, kind)
        elif args.action == "save":
            if args.motion:
                if args.clip:
                    raise ValueError("Use --clip only with --project")
                preset = capture_layer(args.motion, args.composition)
            else:
                source = args.project.expanduser().resolve(strict=True)
                preset = capture(validate(read(source), source.parent), args.clip)
            print(save(library, args.name, preset))
        else:
            preset = load(library, args.name)
            if args.action == "show":
                if preset["kind"] == "remotion":
                    preset["sha256"] = hashlib.sha256(preset["jsx"].encode("utf-8")).hexdigest()
                print(json.dumps(preset, ensure_ascii=False, indent=2))
            else:
                apply(preset, args)
    except (ValueError, OSError, TypeError, KeyError, AttributeError, ArithmeticError,
            subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
