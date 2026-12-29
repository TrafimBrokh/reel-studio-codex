"""Animate a closed polygon or cubic Bezier mask over a local clip."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from alpha_io import render_alpha


def scalar(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"Expected a number in {low}..{high}")
    return value


def node(point):
    if not isinstance(point, list) or len(point) not in (2, 6):
        raise ValueError("Use [x,y] or [x,y,inX,inY,outX,outY] for each point")
    return tuple(scalar(p, -4, 5) for p in (point * 3 if len(point) == 2 else point))


def outline(nodes, size):
    """Flatten each cubic in pixel space. Polygon edges need just their first point."""
    coords = [tuple(q * size[i % 2] for i, q in enumerate(n)) for n in nodes]
    for a, b in zip(coords, coords[1:] + coords[:1]):
        yield a[:2]
        if a[:2] == a[4:] and b[:2] == b[2:4]:
            continue
        length = max(abs(a[i] - 2*a[i+4] + b[i+2]) for i in (0, 1))
        length = max(length, *(abs(a[i+4] - 2*b[i+2] + b[i]) for i in (0, 1)))
        steps = min(512, int((length * 3)**.5) + 2)
        for k in range(1, steps):
            t = k / steps
            u = 1 - t
            yield tuple(u**3*a[i] + 3*u*u*t*a[i+4] + 3*u*t*t*b[i+2] + t**3*b[i]
                        for i in (0, 1))


class PathMask:
    def __init__(self, keys):
        if not isinstance(keys, list) or not keys:
            raise ValueError("Expected a non-empty keyframes array")
        self.times, self.paths = [], []
        for key in keys:
            t = scalar(key["t"], 0, 86400)
            points = key["points"]
            if self.times and t <= self.times[-1]:
                raise ValueError("Key times must increase strictly")
            if not isinstance(points, list) or not 3 <= len(points) <= 1024:
                raise ValueError("Use 3 to 1024 path points")
            if self.paths and len(points) != len(self.paths[0]):
                raise ValueError("Keep the same number and order of points at all keys")
            self.times.append(t)
            self.paths.append([node(p) for p in points])

    def at(self, t):
        right = bisect_right(self.times, t)
        if right == 0:
            return self.paths[0]
        if right == len(self.times):
            return self.paths[-1]
        left = right - 1
        mix = (t - self.times[left]) / (self.times[right] - self.times[left])
        return [tuple(x+(y-x)*mix for x, y in zip(a, b))
                for a, b in zip(self.paths[left], self.paths[right])]

    def __call__(self, alpha, t):
        w, h = alpha.size
        scale = 4 if max(w, h) <= 1280 else 2
        image = Image.new("L", (scale*w, scale*h))
        points = list(outline(self.at(t), image.size))
        ImageDraw.Draw(image).polygon(points, fill=255)
        matte = image.resize((w, h), Image.Resampling.BOX)
        return ImageChops.multiply(alpha, matte)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--path", type=Path, required=True, help="JSON with keyframes and optional fps")
    parser.add_argument("--out", "-o", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = json.loads(args.path.expanduser().read_text(encoding="utf-8"))
        mask = PathMask(data["keyframes"])
        print(render_alpha(args.video, args.out, mask, data.get("fps", 30)))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
