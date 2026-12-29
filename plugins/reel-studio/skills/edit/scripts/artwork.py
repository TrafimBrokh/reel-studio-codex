"""Plan an ImageGen shot, then place the returned artwork in a fresh v2 edit."""
import argparse
import json
import math
import os
import shutil
import tempfile
from pathlib import Path

from PIL import Image
from project import number, snap_clip, string, validate


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def canvas(project):
    return [project["width"], project["height"], project["fps"]]


def brief(args, project, dest):
    width, height, fps = canvas(project)
    across = math.gcd(width, height)
    role = ("Isolate the subject on transparency. Leave clear padding around the silhouette."
            if args.overlay else "Full bleed composition. Keep essential details away from crop edges.")
    prompt = (string(args.prompt, 10000, "prompt").strip() +
              f"\nCompose for a {width//across}:{height//across} video canvas. {role}")
    track = args.track
    if track is None:
        track = 1 + max((c["track"] for c in project["clips"]), default=-1)
    if not 0 <= track <= 31:
        raise ValueError("Choose a free layer with --track 0..31")
    scale = number(args.scale, .05, 5, "scale")
    zoom = number(args.zoom, .05, 5, "zoom")
    number(zoom * scale, .05, 5, "final scale")
    clip = dict(id="artwork", kind="image", track=track, at=args.at, duration=args.duration,
                fit="contain" if args.overlay else "cover", scale=scale,
                x=number(args.x, -4, 5, "x"), y=number(args.y, -4, 5, "y"))
    clip["at"], clip["duration"] = snap_clip(clip, fps)
    if zoom != 1:
        clip["keyframes"] = [dict(t=clip["duration"], scale=scale * zoom)]
    write(dest/"placement.json", dict(canvas=canvas(project), clip=clip))
    write(dest/"imagegen.json", dict(prompt=prompt, transparent_background=args.overlay))


def apply(args, raw, project, dest):
    placement = read(args.brief/"placement.json")
    if placement["canvas"] != canvas(project):
        raise ValueError("Canvas or frame rate changed. Rebuild the brief.")
    clip = placement["clip"]
    if clip.get("kind") != "image" or "path" in clip:
        raise ValueError("Invalid image placement")
    with Image.open(args.image) as image:
        ext = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}.get(image.format)
        if not ext or getattr(image, "n_frames", 1) != 1:
            raise ValueError("Use a still PNG, WebP or JPEG")
        if image.width * image.height > 40000000:
            raise ValueError("Artwork exceeds 40 megapixels")
        image.load()
        if clip["fit"] == "contain":
            lo, hi = image.convert("RGBA").getchannel("A").getextrema()
            if lo == 255 or hi == 0:
                raise ValueError("An overlay needs visible content and a transparent background")
    clip["path"] = "artwork." + ext
    shutil.copyfile(args.image, dest/clip["path"])
    ids = {c["id"] for c in project["clips"]}
    clip["id"] = next(f"art-{i}" for i in range(len(ids)+1) if f"art-{i}" not in ids)
    # Validate in staging, then rebase external files to the final directory.
    validate(dict(raw, clips=project["clips"]+[clip]), dest)
    final = args.out.expanduser().resolve()
    for original, normalized in zip(raw["clips"], project["clips"]):
        if normalized.get("path"):
            original["path"] = os.path.relpath(normalized["path"], final)
    raw["clips"].append(clip)
    write(dest/"project.json", raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    b = modes.add_parser("brief", help="Prepare ImageGen arguments locally")
    a = modes.add_parser("apply", help="Place the generated image in a new project")
    for mode in (a, b):
        mode.add_argument("project", type=Path)
        mode.add_argument("--out", "-o", required=True, type=Path)
    b.add_argument("--prompt", required=True)
    b.add_argument("--at", type=float, default=0)
    b.add_argument("--duration", type=float, default=3)
    b.add_argument("--track", type=int)
    b.add_argument("--overlay", action="store_true", help="Generate a transparent layer")
    for key, default in [("scale", 1), ("zoom", 1), ("x", .5), ("y", .5)]:
        b.add_argument("--"+key, type=float, default=default)
    a.add_argument("brief", type=Path)
    a.add_argument("image", type=Path)
    args = parser.parse_args()
    try:
        path = args.project.expanduser().resolve(strict=True)
        raw = read(path)
        project = validate(raw, path.parent, allow_empty=True)
        out = args.out.expanduser().absolute()
        if out.exists() or out.is_symlink():
            raise ValueError("Choose a fresh output directory")
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as temp:
            dest = Path(temp)/"edit"
            dest.mkdir()
            if args.action == "brief":
                brief(args, project, dest)
            else:
                apply(args, raw, project, dest)
            dest.rename(out)
        print(out/("imagegen.json" if args.action == "brief" else "project.json"))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, Image.DecompressionBombError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
