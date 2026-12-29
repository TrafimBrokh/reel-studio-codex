"""Follow the main face in a shot and create an editable portrait project."""
import argparse
import json
import math
from pathlib import Path
import sys
import tempfile

from reel import dimensions
from vision_stream import analyze, destination, save, shot


def selected_faces(rows, step, subject=None):
    """Start on the largest face or the requested horizontal location. Prefer continuity."""
    previous = None
    samples = []
    for i, row in enumerate(rows):
        candidates = [(x+w/2, y+h/2, w*h, box) for box in row
                      for x, y, w, h, score in (box,) if score >= .35 and min(w, h) > 0]
        if not candidates:
            continue
        if previous is not None and i*step - previous["t"] < .75:
            def distance(face):
                x, y, area, _ = face
                return math.hypot(x-old_x, y-old_y) + .07*abs(math.log(area/old_area))
            best = min(candidates, key=distance)
            if distance(best) > .3:
                continue  # Ignore abrupt jumps to a distant bystander.
        elif subject is not None:
            best = min(candidates, key=lambda face: abs(face[0]-subject))
        else:
            best = max(candidates, key=lambda face: face[2])
        old_x, old_y, old_area, box = best
        x, y, w, h, score = box
        previous = dict(t=i*step, x=x, y=y, width=w, height=h, confidence=score)
        samples.append(previous)
    if not samples:
        raise ValueError("No reliable face found. Try a closer shot or pass --path from track.py.")
    return samples


def motion(samples, source, canvas, duration, zoom, smooth):
    """Use contain plus scale so the full source remains available for animated pans."""
    factors = [n/d for n, d in zip(canvas, source)]
    fill = max(factors)*zoom
    scale = fill/min(factors)
    if scale > 5:
        raise ValueError("Crop requires over 5x scaling. Reduce zoom or choose a wider canvas.")
    coverage = [fill/f for f in factors]
    centers = []
    for box in samples:
        t = box["t"]
        x = box["x"] + box["width"]/2
        y = box["y"] + box["height"]/2
        if not (0 <= t < duration and 0 <= x <= 1 and 0 <= y <= 1
                and 0 < box["width"] <= 1 and 0 < box["height"] <= 1
                and (not centers or centers[-1][0] < t)):
            raise ValueError("Check path timestamps and normalized boxes")
        centers.append((t, x, y))
    if not centers:
        raise ValueError("Empty tracking path")
    keys = []
    left, right = 0, 0
    for t, _, _ in centers:
        while centers[left][0] < t-smooth:
            left += 1
        while right < len(centers) and centers[right][0] <= t+smooth:
            right += 1
        window = centers[left:right]
        weights = [max(0, 1-abs(ts-t)/smooth) if smooth else 1 for ts, _, _ in window]
        key = {"t": t}
        for axis, multiplier, col in zip(("x", "y"), coverage, (1, 2)):
            center = sum(row[col]*w for row, w in zip(window, weights))/sum(weights)
            value = .5 + (.5-center)*multiplier
            key[axis] = max(1-multiplier/2, min(multiplier/2, value))
        keys.append(key)
    keys[0]["t"] = 0
    return dict(scale=scale, x=keys[0]["x"], y=keys[0]["y"], keyframes=keys)


def reframe(args):
    out = destination(args.out)
    fps, stride = 30, 3
    if not 0 <= args.smooth <= 2 or not 1 <= args.zoom <= 5:
        raise ValueError("Choose smoothing in 0..2 seconds and zoom in 1..5")
    if args.subject_x is not None and not 0 <= args.subject_x <= 1:
        raise ValueError("Choose --subject-x in 0..1")
    if args.path and args.subject_x is not None:
        raise ValueError("Use --subject-x only with face detection")
    clip, source = shot(args.video, args.start, args.duration, fps)
    canvas = dimensions(dict(width=source[0], height=source[1]), args.size)
    if max(canvas) > 4096:
        raise ValueError("Use a canvas up to 4096 pixels per side")
    if args.path:
        report = json.loads(args.path.expanduser().read_text(encoding="utf-8"))
        if report["offset"] != clip["offset"] or report["fps"] != fps:
            raise ValueError("Match --start and frame rate to the tracking analysis")
        samples = report["frames"]
    else:
        rows = analyze("reframe", clip, source, fps, stride=stride)
        samples = selected_faces(rows, stride/fps, args.subject_x)
        print(f"Following a face in {len(samples)}/{len(rows)} samples.", file=sys.stderr)
    clip.update(motion(samples, source, canvas, clip["duration"], args.zoom, args.smooth))
    project = dict(version=2, name="Auto reframe", width=canvas[0], height=canvas[1],
                   fps=fps, clips=[clip])
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        save(Path(tmp), out, project, dict(fps=fps, offset=clip["offset"], frames=samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--subject-x", type=float, help="Choose the face nearest this x fraction")
    parser.add_argument("--size", default="1080x1920", help="Output width x height")
    parser.add_argument("--zoom", type=float, default=1.0, help="Extra zoom relative to filling the frame")
    parser.add_argument("--smooth", type=float, default=.35, help="Smoothing radius in seconds")
    parser.add_argument("--path", type=Path, help="Use analysis.json from track.py or a prior reframe")
    parser.add_argument("--start", type=float, default=0.0, help="Source start in seconds")
    parser.add_argument("--duration", type=float, help="Length of this continuous shot in seconds")
    parser.add_argument("-o", "--out", type=Path, required=True, help="Fresh output folder")
    try:
        reframe(parser.parse_args())
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
