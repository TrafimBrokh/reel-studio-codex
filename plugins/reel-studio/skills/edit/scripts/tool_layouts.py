"""Add timed split screens and editable collage cells to a Reel Studio project."""
import argparse
import copy
import itertools
import json
import os
from pathlib import Path

from compositor import _probe
from project import integer, media_info, number, snap_clip, validate


# Left, top, width and height in canvas coordinates. Later cells appear in front.
PRESETS = {
    "vertical": ("Слева и справа", [(0, 0, .5, 1), (.5, 0, .5, 1)]),
    "horizontal": ("Сверху и снизу", [(0, 0, 1, .5), (0, .5, 1, .5)]),
    "grid": ("Сетка 2 × 2", [(x, y, .5, .5) for y in (0, .5) for x in (0, .5)]),
    "feature-left": ("Главный кадр слева", [(0, 0, 2/3, 1), (2/3, 0, 1/3, .5), (2/3, .5, 1/3, .5)]),
    "feature-top": ("Главный кадр сверху", [(0, 0, 1, 2/3), (0, 2/3, .5, 1/3), (.5, 2/3, .5, 1/3)]),
    "triptych": ("Три полосы", [(0, i/3, 1, 1/3) for i in range(3)]),
}
for corner, label, left, top in [
    ("tl", "слева вверху", .04, .04), ("tr", "справа вверху", .64, .04),
    ("bl", "слева внизу", .04, .64), ("br", "справа внизу", .64, .64)
]:
    PRESETS["pip-" + corner] = ("Окно " + label, [(0, 0, 1, 1), (left, top, .32, .32)])


def framing(canvas, source, rect):
    """Cover the cell before clipping, even if it is wider than the canvas."""
    left, top, w, h = rect
    ratio = (source[0]/source[1]) / (canvas["width"]/canvas["height"])
    # The renderer crops 'cover' to the canvas *before* scaling. Keep the
    # whole source if that crop would discard part of the desired cell.
    sw, sh = min(1, ratio), min(1, 1/ratio)
    scale = max(w/sw, h/sh)
    fit = "contain"
    if (w-h)*(ratio-1) <= 0 or scale > 5:
        fit, scale, sw, sh = "cover", max(w, h), 1, 1
    frame = dict(x=left+w/2, y=top+h/2, fit=fit, scale=scale)
    dx, dy = max(0, (1-w/(sw*scale))/2), max(0, (1-h/(sh*scale))/2)
    if max(dx, dy) > 1e-9:
        frame["maskPath"] = [[dx, dy], [1-dx, dy], [1-dx, 1-dy], [dx, 1-dy]]
    return frame


def _tracks(canvas, start, duration, count, locked):
    active = [c for c in canvas["clips"]
              if c["at"] < start+duration-1e-8 and c["at"]+c["duration"] > start+1e-8]
    top = max((c["track"] for c in active if c["kind"] != "audio"), default=-1)
    occupied = {c["track"] for c in active} | locked
    states = canvas.get("trackSettings", {})
    free = [n for n in range(top+1, 32) if n not in occupied
            and not states.get(str(n), {}).get("hidden") and not states.get(str(n), {}).get("solo")]
    if len(free) < count:
        raise ValueError("Недостаточно свободных дорожек над клипами в этом интервале")
    return free[:count]


def compose(project, root, data):
    canvas = validate(project, root, allow_empty=True)
    out = copy.deepcopy(project)
    clips = out["clips"]
    locked = {integer(n, 0, 31, "track") for n in data.get("locked", [])}
    targets = []
    if data["action"] == "replace":
        clip = next((c for c in clips if c["id"] == data["id"]), None)
        if not clip or clip["track"] in locked or clip["kind"] not in ("video", "image"):
            raise ValueError("Выберите ячейку на незаблокированной дорожке")
        slot = clip.get("layout")
        if not isinstance(slot, dict) or slot.get("preset") not in PRESETS:
            raise ValueError("Choose a clip created by the layout tool")
        rects = PRESETS[slot["preset"]][1]
        rects = [rects[integer(slot["cell"], 1, len(rects), "cell")-1]]
        targets.append(clip)
    elif data["action"] == "add":
        preset = data["preset"]
        if preset not in PRESETS:
            raise ValueError("Unknown layout")
        rects = PRESETS[preset][1]
        start, duration = snap_clip(dict(id="layout", at=data["at"], duration=data["duration"]), canvas["fps"])
        tracks = _tracks(canvas, start, duration, len(rects), locked)
        ids = {c["id"] for c in clips}
        group = next(n for n in itertools.count(1)
                     if all(f"layout-{n}-{i}" not in ids for i in range(1, len(rects)+1)))
        audio = integer(data.get("audio", 0), 0, len(rects), "audio cell")
        for i, track in enumerate(tracks, 1):
            targets.append(dict(id=f"layout-{group}-{i}", layout=dict(preset=preset, cell=i),
                                track=track, at=start, duration=duration, volume=int(i == audio)))
        clips.extend(targets)
    else:
        raise ValueError("Unknown layout action")

    paths = data["paths"]
    offsets = data.get("offsets", [0] * len(rects))
    if not all(isinstance(items, list) and len(items) == len(rects) for items in (paths, offsets)):
        raise ValueError(f"Expected {len(rects)} visual sources and matching offsets")
    for clip, rect, path, offset in zip(targets, rects, paths, offsets):
        src = (root/path).resolve(strict=True)
        kind = media_info(src)["kind"]
        if kind not in ("image", "video"):
            raise ValueError("Для ячейки нужно видео или изображение")
        offset = number(offset, 0, 86400, "offset")
        if kind == "image" and offset:
            raise ValueError("У изображения нет смещения по времени")
        frame = framing(canvas, _probe(src, src.stat().st_mtime_ns), rect)
        clip.pop("maskPath", None)
        clip.pop("mask", None)
        # Keep subsequent manual positioning and relative zoom animation.
        if data["action"] == "replace":
            for key in ("x", "y"):
                frame[key] = clip.get(key, frame[key])
            for point in clip.get("keyframes", []):
                if "scale" in point:
                    point["scale"] *= frame["scale"]/clip.get("scale", 1)
        clip.update(frame, kind=kind, path=path, offset=offset)
    validate(out, root)
    return dict(project=out, focus=targets[0]["id"])


def handle(session, data):
    if data["action"] == "presets":
        return dict(presets=PRESETS)
    paths = data["paths"]
    if not isinstance(paths, list) or any(p not in session.assets for p in paths):
        raise ValueError("Сначала импортируйте все файлы в Медиа")
    return compose(data["project"], session.root, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    add = modes.add_parser("add")
    replace = modes.add_parser("replace")
    for mode in (add, replace):
        mode.add_argument("project", type=Path)
        mode.add_argument("-o", "--out", required=True, type=Path)
    add.add_argument("preset", choices=PRESETS)
    add.add_argument("paths", nargs="+", help="Media relative to the project file")
    add.add_argument("--at", type=float, default=0)
    add.add_argument("--duration", type=float, default=3)
    add.add_argument("--offsets", type=float, nargs="+", help="Source seconds, in cell order")
    add.add_argument("--audio", type=int, default=0, help="Audible cell, starting at 1. Default mutes all cells")
    replace.add_argument("id", help="Layout clip ID")
    replace.add_argument("path", help="New media relative to the project file")
    replace.add_argument("--offset", type=float, default=0)
    args = parser.parse_args()
    try:
        path = args.project.expanduser().resolve(strict=True)
        out = args.out.expanduser()
        if out.suffix.lower() != ".json":
            raise ValueError("Choose a new JSON file")
        data = vars(args).copy()
        if args.action == "replace":
            data.update(paths=[args.path], offsets=[args.offset])
        elif args.offsets is None:
            del data["offsets"]
        result = compose(json.loads(path.read_bytes()), path.parent, data)
        out.parent.mkdir(parents=True, exist_ok=True)
        for clip in result["project"]["clips"]:
            if clip.get("path"):
                clip["path"] = os.path.relpath((path.parent/clip["path"]).resolve(), out.parent.resolve())
        with out.open("x", encoding="utf-8") as file:
            json.dump(result["project"], file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
        print(out.resolve())
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
