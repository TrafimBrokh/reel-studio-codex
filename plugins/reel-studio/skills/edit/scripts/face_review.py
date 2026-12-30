"""Review faces, frame edges and text on the exported picture with Apple Vision."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from compositor import _properties, _text, _value
from project import media_info, snap_clip, validate
from reel import FF, local
from tracks import bus

MAX_SAMPLES = 96
MAX_ISSUES = 128
EDGE = .025


def _observe(video, info, times):
    """Reuse the local RGB worker protocol. Long exports get sparse seeks."""
    if sys.platform != "darwin":
        raise ValueError("Apple Vision review requires macOS and Swift command line tools")
    width, height = info["width"], info["height"]
    factor = min(1, 768 / max(width, height))
    w, h = (max(1, round(d * factor)) for d in (width, height))
    src = Path(__file__)
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as frames:
        end = time.monotonic() + 120

        def invoke(cmd, **kwargs):
            try:
                result = subprocess.run(cmd, stderr=subprocess.PIPE, timeout=max(.01, end-time.monotonic()),
                                        **kwargs)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Apple Vision review exceeded two minutes") from exc
            if result.returncode:
                raise ValueError(result.stderr.decode(errors="replace")[-800:] or "Frame analysis failed")
            return result.stdout

        worker = str(Path(tmp)/"faces")
        invoke(["xcrun", "swiftc", str(src.with_name("vision_stream.swift")),
                str(src.with_suffix(".swift")), "-o", worker])
        # Stream short edits once. Avoid decoding every frame of a long movie.
        sparse = info["duration"] > 45
        for t in (times if sparse else [0]):
            seek = ["-ss", str(t)] if sparse else []
            rate = len(times) / info["duration"]
            filters = [] if sparse else [f"fps={rate:.10f}:start_time=0:round=up",
                                         "tpad=stop_mode=clone:stop=1"]
            filters.extend([f"scale={w}:{h}", "setsar=1"])
            invoke(FF + ["-xerror", "-threads", "2", "-filter_threads", "2", *seek,
                         "-protocol_whitelist", "file", "-i", str(video), "-map", "0:V:0", "-an",
                         "-vf", ",".join(filters), "-frames:v", str(1 if sparse else len(times)),
                         "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"], stdout=frames)
        if frames.tell() != len(times)*w*h*3:
            raise ValueError("Could not decode the expected video samples")
        frames.seek(0)
        data = invoke([worker, str(w), str(h)], stdin=frames, stdout=subprocess.PIPE)
    rows = [json.loads(line) for line in data.splitlines()]
    if len(rows) != len(times):
        raise ValueError("Incomplete Vision results")
    return rows


def _titles(project, info):
    if project is None:
        return [], None
    data = project if isinstance(project, dict) else json.loads(local(project).read_text(encoding="utf-8"))
    # Project media need not be online. Only normalize text, without opening any referenced paths.
    if not isinstance(data, dict) or not isinstance(data.get("clips"), list) or not data["clips"]:
        raise ValueError("Expected a non-empty timeline")
    if not all(isinstance(c, dict) for c in data["clips"]):
        raise ValueError("Expected timeline clips")
    parsed = bus(validate(dict(data, clips=[c for c in data["clips"] if c.get("kind") == "text"]),
                          Path.cwd(), allow_empty=True))
    width, height, fps = (parsed[k] for k in ("width", "height", "fps"))
    duration = max(sum(snap_clip(c, fps)) for c in data["clips"])
    if (abs(duration-info["duration"]) > 1/fps+.001 or
            abs(info["width"]*height/width-info["height"]) > 1):
        return [], False
    titles = []
    for c in parsed["clips"]:
        curves = _properties(c)[:5]
        if max(curves[4][1].values()) <= .1:
            continue
        _, _, dims = _text(c, width)
        movable = not (c["rotation"] or c["mask"] != "none" or c.get("maskPath") or
                       any(set(k) & {"x", "y", "scale", "rotation"} for k in c["keyframes"]))
        titles.append((c, curves, dims, (width, height), movable))
    return titles, True


def _box(title, at):
    clip, curves, (w, h), (width, height), _ = title
    t = at-clip["at"]
    if not 0 <= t < clip["duration"]:
        return None
    x, y, scale, rotation, alpha = (_value(curve, t) for curve in curves)
    alpha *= min(1, t/clip["fadeIn"] if clip["fadeIn"] else 1,
                 (clip["duration"]-t)/clip["fadeOut"] if clip["fadeOut"] else 1)
    if alpha <= .1:
        return None
    a = math.radians(rotation)
    dx = (abs(math.cos(a))*w + abs(math.sin(a))*h)*scale/(2*width)
    dy = (abs(math.sin(a))*w + abs(math.cos(a))*h)*scale/(2*height)
    return (x-dx, y-dy, x+dx, y+dy)


def _area(b):
    return max(0, b[2]-b[0])*max(0, b[3]-b[1])


def _overlap(a, b):
    overlap = (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))
    return _area(overlap) / max(1e-10, min(_area(a), _area(b)))


def _lane(box, obstacles):
    left, top, right, bottom = box
    center, half = (top+bottom)/2, (bottom-top)/2
    if left < .07 or right > .88:
        return None
    blocked = [(y-.035-half, b+.035+half) for x, y, r, b in obstacles
               if x-.025 < right and r+.025 > left]
    candidates = (i/100 for i in range(11, 82) if .11+half <= i/100 <= .81-half)
    return min((y for y in candidates if all(y < lo or y > hi for lo, hi in blocked)),
               default=None, key=lambda y: abs(y-center))


def _boxes(row):
    faces, text = [], []
    for item in row:
        x, y, w, h, score = item[:5]
        if score < .5 or w <= 0 or h <= 0:
            continue
        box = (max(0, x), max(0, y), min(1, x+w), min(1, y+h))
        if _area(box) > 0:
            (faces if len(item) == 5 else text).append(box)
    return faces, text


def _scan(duration, times, rows, titles, aligned):
    step = duration/len(times)
    observations = []
    events = {}
    seen = edges = overlaps = 0

    def flag(index, code, message, evidence, clip_id=None):
        windows = events.setdefault((code, clip_id), [])
        start = times[index]
        # A sparse observation is evidence for one frame, not a long interval.
        end = min(duration, start+min(step, .5))
        if windows and abs(windows[-1]["end"]-start) < 1e-6:
            windows[-1]["end"] = end
            windows[-1]["evidence"]["hits"] += 1
        else:
            issue = dict(code=code, start=start, end=end, message=message, severity="warning",
                         evidence=dict(evidence, hits=1))
            if clip_id is not None:
                issue["clipId"] = clip_id
            windows.append(issue)

    for i, (at, row) in enumerate(zip(times, rows)):
        faces, ocr = _boxes(row)
        labels = {t[0]["id"]: box for t in titles if (box := _box(t, at))}
        observations.append((faces, labels, ocr))
        if not faces:
            continue
        seen += 1
        edge = [b for b in faces if _area(b) >= .012 and
                min(b[0], b[1], 1-b[2], 1-b[3]) < EDGE]
        if edge:
            edges += 1
            near = max(edge, key=_area)
            sides = [side for distance, side in zip([near[0], near[1], 1-near[2], 1-near[3]],
                                                     ["слева", "сверху", "справа", "снизу"])
                     if distance < EDGE]
            flag(i, "face_edge", "Лицо у края кадра " + " и ".join(sides) +
                 ". Проверьте кадрирование и оставьте больше места.", dict(faceBox=near))
        touched = False
        for key, box in labels.items():
            if any(_overlap(box, face) >= .1 for face in faces):
                flag(i, "face_title", "Титр может закрывать лицо. Проверьте его положение.",
                     dict(titleBox=box), key)
                touched = True
        for box in ocr:
            if (not any(_overlap(box, native) >= .5 for native in labels.values()) and
                    any(_overlap(box, face) >= .25 for face in faces)):
                flag(i, "face_title", "На лице обнаружен текст. Проверьте исходник и графику.",
                     dict(titleBox=box))
                touched = True
                break
        overlaps += touched

    # A proposed lane must clear every observed face for the life of the title.
    for title in titles:
        c = title[0]
        hits = events.get(("face_title", c["id"]))
        if not hits or not title[-1] or step > .5:
            continue
        boxes, other = set(), set()
        for at, (faces, labels, ocr) in zip(times, observations):
            if c["at"] <= at < c["at"]+c["duration"]:
                boxes.update(faces)
                other.update(b for k, b in labels.items() if k != c["id"])
                other.update(ocr)
        if len(boxes) > 64:
            continue
        y = _lane(hits[0]["evidence"]["titleBox"], boxes | other)
        for hit in hits:
            hit["evidence"]["faceBoxes"] = sorted(boxes)
            if y is not None:
                hit["evidence"]["suggestedY"] = y

    issues = sorted((issue for windows in events.values() for issue in windows),
                    key=lambda item: item["start"])
    for item in issues:
        for key in ("start", "end"):
            item[key] = round(item[key], 5)
    return dict(duration=duration, issues=issues[:MAX_ISSUES],
                summary=dict(samples=len(times), framesWithFaces=seen, overlaps=overlaps,
                             edgeFrames=edges, projectAligned=aligned, truncated=len(issues) > MAX_ISSUES))


def analyze(video, project=None):
    """Measure an export locally. Project may be a path or a v2 project dictionary."""
    path = local(video)
    info = media_info(path)
    if info["kind"] != "video" or min(info["width"], info["height"]) <= 0:
        raise ValueError("Select an exported video")
    titles, aligned = _titles(project, info)
    duration = info["duration"]
    count = min(MAX_SAMPLES, max(1, math.ceil(duration*3)))
    times = [duration*i/count for i in range(count)]
    return _scan(duration, times, _observe(path, info, times), titles, aligned)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--out", type=Path, help="New private report file (default stdout)")
    args = parser.parse_args()
    try:
        report = json.dumps(analyze(args.video, args.project), ensure_ascii=False, allow_nan=False, indent=2)
        if args.out:
            with args.out.open("x", encoding="utf-8") as file:
                file.write(report+"\n")
        else:
            print(report)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
