"""Add or revise an editable vector clip and bake a new transparent image for playback."""
import argparse
import json
import math
import os
import secrets
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from project import color, integer, number, snap_clip, validate


def clean_vector(raw):
    """Points hold an anchor and optionally its incoming and outgoing cubic controls."""
    if not isinstance(raw, dict):
        raise ValueError("Expected vector geometry")
    shape = raw.get("shape", "path")
    if shape not in ("path", "rectangle", "ellipse", "star", "arrow", "line"):
        raise ValueError("Unknown vector shape")
    closed = raw.get("closed", True)
    if type(closed) is not bool:
        raise ValueError("Expected a boolean for closed")
    points = raw.get("points")
    if not isinstance(points, list) or not (3 if closed else 2) <= len(points) <= 128:
        raise ValueError("Use up to 128 points, at least 3 for a closed path or 2 for a line")
    for p in points:
        if not isinstance(p, list) or len(p) not in (2, 6):
            raise ValueError("Use two coordinates or six including both control handles")
        for value in p:
            number(value, 0, 512, "coordinate")
    fill = None if raw.get("fill") is None else color(raw["fill"])
    stroke = None if raw.get("stroke") is None else color(raw["stroke"])
    width = number(raw.get("width", 6), .25, 96, "stroke width")
    if not stroke and not (closed and fill):
        raise ValueError("Add a stroke or a closed fill")
    return dict(shape=shape, points=points, closed=closed, fill=fill, stroke=stroke, width=width)


def flatten(vector, scale):
    points = vector["points"]
    line = [tuple(points[0][:2])]
    for a, b in zip(points, points[1:] + (points[:1] if vector["closed"] else [])):
        if len(a) == len(b) == 2:
            line.append(tuple(b))
            continue
        p, q = a[4:] or a[:2], b[2:4] or b[:2]
        # Bound interpolation error from the maximum magnitude of the second derivative.
        bend = max(math.hypot(*(x-2*y+z for x, y, z in zip(u, v, w)))
                   for u, v, w in ((a, p, q), (p, q, b)))
        steps = max(1, math.ceil(math.sqrt(3*bend*scale)))
        for i in range(1, steps+1):
            t = i/steps
            s = 1-t
            line.append(tuple(s**3*x + 3*s*t*(s*y+t*z) + t**3*w
                              for x, y, z, w in zip(a, p, q, b)))
    return [(round(x*scale), round(y*scale)) for x, y in line]


def raster(vector, size):
    side = min(4096, 2*size)
    scale = side/512
    image = Image.new("RGBA", (side, side))
    draw = ImageDraw.Draw(image)
    points = flatten(vector, scale)
    if vector["closed"] and vector["fill"]:
        draw.polygon(points, fill=vector["fill"])
    stroke = vector["stroke"]
    if stroke:
        width = max(1, round(vector["width"]*scale))
        draw.line(points, fill=stroke, width=width, joint="curve")
        r = (width-1)/2
        for x, y in (points[0], points[-1]):
            draw.ellipse((x-r, y-r, x+r, y+r), fill=stroke)
    return image.resize((size, size), Image.Resampling.LANCZOS) if size != side else image


def compose(project, raw, root, storage, *, clip_id=None, at=0, duration=3, track=None):
    """Copy the affected clip, leaving all older images intact for history and duplicates."""
    vector = clean_vector(raw)
    clips = [dict(c) for c in project["clips"]]
    if clip_id is None:
        if track is None:
            track = 1 + max((c["track"] for c in clips), default=-1)
        clip = dict(id="vector-" + secrets.token_hex(6), kind="image", fit="contain",
                    at=at, duration=duration, track=integer(track, 0, 31, "track"))
        clip["at"], clip["duration"] = snap_clip(clip, project.get("fps", 30))
        clips.append(clip)
    else:
        clip = next((c for c in clips if c["id"] == clip_id), None)
        if not clip or clip.get("kind") != "image" or "vector" not in clip:
            raise ValueError("Select an existing vector layer")
    clip["vector"] = vector
    # Match the compositor's peak scale limit, with headroom for later timeline zooms.
    peak = max([2, clip.get("scale", 1)] + [k.get("scale", 1) for k in clip.get("keyframes", [])])
    dims = project.get("width", 1080), project.get("height", 1920)
    extent = (min if clip.get("fit") == "contain" else max)(dims)
    size = min(4096, max(1024, math.ceil(extent*peak)))
    image = raster(vector, size)
    with tempfile.NamedTemporaryFile(dir=storage, prefix="vector-", suffix=".png", delete=False) as file:
        path = Path(file.name)
        try:
            image.save(file, "PNG")
        except Exception:
            path.unlink(missing_ok=True)
            raise
    clip["path"] = os.path.relpath(path, root)
    return dict(project, clips=clips), clip["id"]


def handle(session, data):
    project, clip_id = compose(data["project"], data.get("vector"), session.root, session.storage,
                               clip_id=data.get("id"), at=data.get("at", 0),
                               duration=data.get("duration", 3), track=data.get("track"))
    clip = next(c for c in project["clips"] if c["id"] == clip_id)
    with session.lock:
        session.add(clip["path"])
    return {"project": project, "id": clip_id}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("vector", type=Path, help="Local vector geometry JSON")
    parser.add_argument("--clip", help="Update a vector clip by ID, preserving its timing and transforms")
    parser.add_argument("--at", type=float, default=0, help="Start in seconds for a new clip")
    parser.add_argument("--duration", type=float, default=3, help="Seconds for a new clip")
    parser.add_argument("--out", type=Path, required=True, help="New project JSON")
    args = parser.parse_args()
    try:
        if args.out.suffix.lower() != ".json" or args.out.exists() or args.out.is_symlink():
            raise ValueError("Choose a new .json file")
        source = args.project.resolve()
        project = json.loads(source.read_text(encoding="utf-8"))
        validate(project, source.parent, allow_empty=True)
        for clip in project["clips"]:
            if clip.get("path"):
                clip["path"] = os.path.relpath(source.parent / clip["path"], args.out.parent)
        raw = json.loads(args.vector.read_text(encoding="utf-8"))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        result, clip_id = compose(project, raw, args.out.parent, args.out.parent, clip_id=args.clip,
                                  at=args.at, duration=args.duration)
        validate(result, args.out.parent)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(result, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
        print(args.out.resolve(), clip_id)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
