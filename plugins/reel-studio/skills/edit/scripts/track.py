"""Follow a selected rectangle through one shot. Add a moving label or masked blur."""
import argparse
import math
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFilter

from reel import FF
from vision_stream import analyze, destination, save, shot


def path_for(rows, fps, threshold):
    points = []
    for i, row in enumerate(rows):
        if not row:
            raise ValueError(f"No object at {i/fps:.3f}s")
        x, y, w, h, score = row[0]
        if (not all(map(math.isfinite, row[0])) or score < threshold or w <= 0 or h <= 0
                or not (0 <= x+w/2 <= 1 and 0 <= y+h/2 <= 1)):
            raise ValueError(f"Object lost at {i/fps:.3f}s into shot. Trim or choose another box.")
        points.append(dict(t=i/fps, x=x, y=y, width=w, height=h, confidence=score))
    return points


def blur_layer(path, clip, size, fps, points):
    """Feed a feathered moving selection to FFmpeg, retaining alpha for editing."""
    width, height = size
    ratio = min(1, 640/max(size))
    w, h = (round(d*ratio) for d in size)
    graph = (f"[0:V:0]fps={fps}:start_time=0:round=up,tpad=stop_mode=clone:stop=2,"
             f"scale={width}:{height},format=yuv444p,gblur=sigma={max(4,min(size)/32)}[blur];"
             f"[1:v]scale={width}:{height},format=gray[alpha];"
             "[blur][alpha]alphamerge=shortest=1[out]")
    command = FF + ["-xerror", "-ss", str(clip["offset"]), "-protocol_whitelist", "file",
                    "-i", clip["path"], "-f", "rawvideo", "-pixel_format", "gray", "-framerate",
                    str(fps), "-video_size", f"{w}x{h}", "-i", "pipe:0", "-filter_complex", graph,
                    "-map", "[out]", "-an", "-frames:v", str(len(points)), "-c:v", "prores_ks",
                    "-profile:v", "4", "-pix_fmt", "yuva444p10le", "-map_metadata", "-1", str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for point in points:
            mask = Image.new("L", (w, h))
            x, y = point["x"]*w, point["y"]*h
            dx, dy = point["width"]*w, point["height"]*h
            bounds = (x-.12*dx, y-.12*dy, x+1.12*dx, y+1.12*dy)
            ImageDraw.Draw(mask).rounded_rectangle(bounds, radius=.16*min(dx, dy), fill=255)
            encoder.stdin.write(mask.filter(ImageFilter.GaussianBlur(radius=.03*min(dx, dy))).tobytes())
    if encoder.returncode:
        raise ValueError("Cannot create tracked blur")


def track(args):
    out = destination(args.out)
    fps = 30
    clip, size = shot(args.video, args.start, args.duration, fps)
    if min(size) < 64 or max(size)/min(size) > 16:
        raise ValueError("Use source dimensions of at least 64 px and aspect ratio below 16:1")
    x, y, w, h = args.box
    if not (0 <= x < x+w <= 1 and 0 <= y < y+h <= 1
            and min(w*size[0], h*size[1])*min(1,960/max(size)) >= 8):
        raise ValueError("Choose a visible box within the first frame, at least 8 analysis pixels across")
    if not 0 <= args.confidence <= 1:
        raise ValueError("Confidence threshold must be in 0..1")
    rows = analyze("track", clip, size, fps, args.box)
    points = path_for(rows, fps, args.confidence)
    ratio = min(1, 4096/max(size))
    width, height = (round(d*ratio/2)*2 for d in size)
    project = dict(version=2, name="Object track", fps=fps, width=width, height=height, clips=[clip])
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)
        if args.blur:
            blur_layer(folder/"blur.mov", clip, (width, height), fps, points)
            project["clips"].append(dict(id="blur", track=1, kind="video", path="blur.mov",
                                         at=0, duration=clip["duration"], volume=0))
        if args.label is not None or not args.blur:
            font = max(10, round(.055*min(width, height)))
            keys = [dict(t=p["t"], x=max(.12, min(.88, p["x"] + p["width"]/2)),
                         y=max(font/height, p["y"]-font/height)) for p in points]
            project["clips"].append(dict(id="label", track=2, kind="text", text=args.label or "Here",
                                         at=0, duration=clip["duration"], fontSize=font,
                                         x=keys[0]["x"], y=keys[0]["y"], keyframes=keys))
        save(folder, out, project, dict(fps=fps, offset=clip["offset"], frames=points))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--box", nargs=4, type=float, required=True, metavar=("X","Y","WIDTH","HEIGHT"),
                        help="Initial upright rectangle in 0..1 fractions, origin at top left")
    parser.add_argument("--label", help="Short moving title above the selection")
    parser.add_argument("--blur", action="store_true", help="Add an independent tracked blur layer")
    parser.add_argument("--confidence", type=float, default=.35)
    parser.add_argument("--start", type=float, default=0.0, help="Source start time in seconds")
    parser.add_argument("--duration", type=float, help="Length of this continuous shot in seconds")
    parser.add_argument("-o", "--out", required=True, type=Path, help="Fresh output folder")
    try:
        track(parser.parse_args())
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
