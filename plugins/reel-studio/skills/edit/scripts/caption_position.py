"""Place native and karaoke captions clear of faces in the final shot geometry."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from compositor import _text, render_video
from karaoke import save
from project import media_info, validate
from tracks import bus
from vision_stream import analyze


def face_samples(project, ids, video, stride):
    """Measure the visible composition before adding captions, or an aligned video."""
    fps, width, height = (project[k] for k in ("fps", "width", "height"))
    duration = max(c["at"] + c["duration"] for c in project["clips"])
    with tempfile.TemporaryDirectory() as work:
        if video is None:
            ratio = min(1, 960 / max(width, height))
            size = tuple(2 * round(n * ratio / 2) for n in (width, height))
            proxy = dict(bus(project), width=size[0], height=size[1])
            proxy["clips"] = [dict(c) for c in proxy["clips"]]
            for clip in proxy["clips"]:
                if clip["id"] in ids:
                    # An audio placeholder keeps trailing caption time on the silent proxy.
                    clip["kind"] = "audio"
                elif clip["kind"] == "text":
                    clip["fontSize"] = max(1, round(clip["fontSize"] * ratio))
            video = Path(work) / "preview.mp4"
            render_video(proxy, video)
        else:
            video = video.expanduser().resolve(strict=True)
            meta = media_info(video)
            size = meta["width"], meta["height"]
            if (meta["kind"] != "video" or abs(meta["duration"] - duration) > 1/fps
                    or abs(size[0] * height / width - size[1]) > 1):
                raise ValueError("Supply a video matching the project aspect ratio and duration")
        clip = dict(path=str(video), duration=duration, offset=0)
        return analyze("reframe", clip, size, fps, stride=stride)


def bounds(clip, width, height):
    """Conservative horizontal extent and half-height in output coordinates."""
    points = clip["keyframes"]
    if clip["rotation"] or any("rotation" in k or "y" in k for k in points):
        raise ValueError(f"Remove rotation and vertical animation from {clip['id']} before positioning")
    if clip["kind"] == "text":
        _, _, (w, h) = _text(clip, width)
    elif clip["kind"] == "image" and clip["fit"] == "contain":
        media = media_info(clip["path"])
        w, h = media["width"], media["height"]
        ratio = min(width/w, height/h)
        w, h = w*ratio, h*ratio
    else:
        raise ValueError("Expected text captions or contain-fit karaoke plates")
    scale = max([clip["scale"]] + [k["scale"] for k in points if "scale" in k])
    xs = [clip["x"]] + [k["x"] for k in points if "x" in k]
    dx, dy = scale*w/(2*width), scale*h/(2*height)
    if dy > .48:
        raise ValueError(f"Reduce the size of {clip['id']} to leave vertical margins")
    return min(xs)-dx, max(xs)+dx, dy


def placement(rows, start, end, stride, box, preferred, previous=None):
    """Minimise collisions first, then jumps and distance from the preferred position."""
    left, right, half = box
    edge = half + .02
    lanes = {max(edge, min(1-edge, preferred))}
    lanes.update(edge + (1-2*edge)*i/16 for i in range(17))
    if previous is not None and edge <= previous <= 1-edge:
        lanes.add(previous)
    lanes = sorted(lanes)
    # A lexicographic cost guarantees a clear lane wins over a shorter move.
    costs = {y: (0, 0, .03 if previous is not None and y != previous else 0) for y in lanes}
    history = []
    for i in range(start//stride, (end-1)//stride + 1):
        faces = [(y-.035, y+h+.035) for x,y,w,h,score in rows[i]
                 if score >= .35 and w > 0 and h > 0 and left < x+w+.02 and right > x-.02]
        best = min(costs, key=costs.get)
        step, parents = {}, {}
        for y in lanes:
            hits = [max(0, min(y+half, hi)-max(y-half, lo)) for lo, hi in faces]
            a, b, c = costs[best]
            parent = best if (a, b, c+1) < costs[y] else y
            a, b, c = costs[parent]
            step[y] = (a+sum(h > 0 for h in hits), b+sum(hits),
                       c + (parent != y) + abs(y-preferred)*.1)
            parents[y] = parent
        history.append((max(start, i*stride), parents))
        costs = step
    current = min(costs, key=costs.get)
    conflicts = costs[current][0]
    path = []
    for frame, parents in reversed(history):
        if frame == start or parents[current] != current:
            path.append((frame, current))
        current = parents[current]
    return list(reversed(path)), conflicts


def apply_path(raw, path, fps):
    start, prev = path[0]
    raw["y"] = prev
    if len(path) == 1:
        return
    # Hold the last position up to the frame before the change. Never sweep across a face.
    keys = {0: prev}
    for frame, y in path[1:]:
        keys[frame-start-1] = prev
        keys[frame-start] = prev = y
    points = raw.setdefault("keyframes", [])
    points.extend(dict(t=frame/fps, y=y) for frame, y in keys.items())
    points.sort(key=lambda k: k["t"])


def position(project, out, video=None, samples=6):
    project = project.expanduser().resolve(strict=True)
    out = out.expanduser().absolute()
    if out.exists() or out.is_symlink() or out.suffix.lower() != ".json":
        raise ValueError("Choose a fresh .json output path")
    data = json.loads(project.read_text(encoding="utf-8"))
    parsed = validate(data, project.parent)
    fps = parsed["fps"]
    if not 1 <= samples <= fps:
        raise ValueError("Choose a sample rate from 1 to the project fps")
    stride = max(1, round(fps/samples))
    captions = []
    for raw, clip in zip(data["clips"], parsed["clips"]):
        if clip.get("path"):
            raw["path"] = os.path.relpath(clip["path"], out.parent.resolve())
        if clip.get("caption") or raw.get("karaoke"):
            box = bounds(clip, parsed["width"], parsed["height"])
            captions.append((clip, raw, box))
    if not captions:
        raise ValueError("Mark native text clips with caption=true or generate karaoke first")
    rows = face_samples(parsed, {c["id"] for c, _, _ in captions}, video, stride)
    previous = {}
    report = dict(captions=len(captions), moves=0, remainingOverlaps=0,
                  framesWithFaces=sum(any(b[4] >= .35 for b in row) for row in rows))
    for clip, raw, box in sorted(captions, key=lambda row: row[0]["at"]):
        start = round(clip["at"]*fps)
        end = start + round(clip["duration"]*fps)
        last, y = previous.get(clip["track"], (-fps, None))
        path, hits = placement(rows, start, end, stride, box, clip["y"],
                               y if 0 <= start-last < fps/2 else None)
        apply_path(raw, path, fps)
        previous[clip["track"]] = end, path[-1][1]
        report["moves"] += len(path)-1 + (path[0][1] != clip["y"])
        report["remainingOverlaps"] += hits
    out.parent.mkdir(parents=True, exist_ok=True)
    validate(data, out.parent)
    save(out, data)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("-o", "--out", required=True, type=Path)
    parser.add_argument("--video", type=Path, help="Aligned caption-free video, skipping the proxy render")
    parser.add_argument("--samples", type=int, default=6, help="Approximate checks per second")
    args = parser.parse_args()
    try:
        print(json.dumps(position(args.project, args.out, args.video, args.samples)))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
