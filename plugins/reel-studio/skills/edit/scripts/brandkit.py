"""Save a reusable palette and optional logo, then apply them to an editable timeline."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path

from project import color, media_info, number, portable, validate

PALETTES = json.loads((Path(__file__).resolve().parents[1] / "assets/palettes.json").read_text())
FIELDS = ("background", "title", "caption", "accent")
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    if path.suffix.lower() != ".json":
        raise ValueError("Choose a new JSON path")
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(text + "\n")


def check(brand, base):
    if brand.get("brandVersion") != 1:
        raise ValueError("Expected a Reel Studio brand kit v1")
    for field in FIELDS:
        color(brand[field])
    if not brand.get("logo"):
        return
    logo = brand["logo"]
    if logo["corner"] not in CORNERS:
        raise ValueError("Invalid logo corner")
    number(logo["width"], .05, .5, "logo width")
    number(logo["margin"], 0, .24, "logo margin")
    number(logo["opacity"], 0, 1, "logo opacity")
    path = (base / logo["path"]).resolve()
    info = media_info(path)
    if info["kind"] != "image" or not info["width"] or not info["height"]:
        raise ValueError("Choose a logo image")
    return path, info


def add_logo(project, normalized, props, asset):
    source, info = asset
    w, h = normalized["width"], normalized["height"]
    fit = min(w / info["width"], h / info["height"])
    nw, nh = info["width"] * fit / w, info["height"] * fit / h
    scale = min(props["width"] / nw, .24 / nh)
    x = props["margin"] + nw * scale / 2
    y = props["margin"] + nh * scale / 2
    existing = {c["id"] for c in normalized["clips"]}
    uid = "brand-logo"
    while uid in existing:
        uid += "-"
    top = max(c["track"] for c in normalized["clips"])
    end = max(c["at"] + c["duration"] for c in normalized["clips"])
    project["clips"].append({
        "id": uid, "kind": "image", "path": str(source), "track": min(top+1, 31),
        "at": 0, "duration": end, "fit": "contain", "opacity": props["opacity"],
        "x": 1-x if props["corner"].endswith("right") else x,
        "y": 1-y if props["corner"].startswith("bottom") else y,
        "scale": scale, "brandOverlay": True
    })


def apply(project, root, brand, base, destination, accents=()):
    asset = check(brand, base)
    result = deepcopy(project)
    result["clips"] = [c for c in result["clips"] if not
                       (c["kind"] == "image" and c.get("brandOverlay") is True)]
    normalized = validate(result, root)
    result["background"] = brand["background"]
    unknown = set(accents)
    for clip, source in zip(result["clips"], normalized["clips"]):
        if clip["kind"] == "text":
            role = "caption" if clip.get("caption") else "title"
            if clip["id"] in accents:
                role = "accent"
                unknown.discard(clip["id"])
            clip["color"] = brand[role]
        else:
            clip["path"] = source["path"]
    if unknown:
        raise ValueError("Unknown text clip IDs: " + ", ".join(sorted(unknown)))
    if asset:
        add_logo(result, normalized, brand["logo"], asset)
    validate(result, root)
    return portable(result, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("list", help="Show built-in palettes")
    new = modes.add_parser("new", help="Create a palette and optional logo profile")
    new.add_argument("--palette", choices=PALETTES, default="lagoon")
    for field in FIELDS:
        new.add_argument("--" + field, metavar="#RRGGBB")
    new.add_argument("--logo", type=Path)
    new.add_argument("--corner", choices=CORNERS, default="top-right")
    new.add_argument("--width", type=float, default=.15, help="Fraction of canvas width")
    new.add_argument("--margin", type=float, default=.08)
    new.add_argument("--opacity", type=float, default=.95)
    style = modes.add_parser("apply", help="Style a project and write a new editable timeline")
    style.add_argument("project", type=Path)
    style.add_argument("kit", help="Saved kit path or a built-in palette name")
    style.add_argument("--accent-id", action="append", default=[], metavar="TEXT_CLIP_ID")
    for mode in (new, style):
        mode.add_argument("--out", "-o", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "list":
            print(json.dumps(PALETTES, indent=2))
            return
        output = args.out.expanduser()
        base = output.parent.resolve()
        if args.action == "new":
            result = dict(PALETTES[args.palette], brandVersion=1)
            for field in FIELDS:
                if getattr(args, field) is not None:
                    result[field] = getattr(args, field)
            if args.logo:
                source = args.logo.expanduser().resolve(strict=True)
                result["logo"] = dict(path=str(source), width=args.width, corner=args.corner,
                                      opacity=args.opacity, margin=args.margin)
                check(result, base)
                result["logo"]["path"] = os.path.relpath(source, base)
            else:
                check(result, base)
        else:
            source = args.project.expanduser().resolve(strict=True)
            if args.kit in PALETTES:
                kit = dict(PALETTES[args.kit], brandVersion=1)
                kit_root = Path.cwd()
            else:
                kit_path = Path(args.kit).expanduser().resolve(strict=True)
                kit, kit_root = read(kit_path), kit_path.parent
            result = apply(read(source), source.parent, kit, kit_root, base, args.accent_id)
        write(output, result)
        print(output.resolve())
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
