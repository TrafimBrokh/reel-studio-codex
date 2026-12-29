"""Refine a straight-alpha video layer with independent, animatable edge controls."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path

from PIL import ImageChops, ImageFilter

from alpha_io import render_alpha


LIMITS = {"expand": (-512, 512), "feather": (0, 512), "opacity": (0, 1)}


def expand(image, pixels):
    """Apply a square max/min filter in logarithmically many passes."""
    if pixels < 0:
        return ImageChops.invert(expand(ImageChops.invert(image), -pixels))
    w, h = image.size
    for axis in (0, 1):
        reach = 0
        while reach < pixels:
            # Combine three overlapping spans. A gap would leave holes in thin lines.
            step = min(2*reach + 1, pixels-reach)
            x, y = (0, step) if axis else (step, 0)
            a = image.crop((x, y, w+x, h+y))
            b = image.crop((-x, -y, w-x, h-y))
            # Replicate the end samples so each shifted span reaches the border.
            if x:
                a.paste(image.crop((w-1, 0, w, h)).resize((x, h)), (w-x, 0))
                b.paste(image.crop((0, 0, 1, h)).resize((x, h)), (0, 0))
            else:
                a.paste(image.crop((0, h-1, w, h)).resize((w, y)), (0, h-y))
                b.paste(image.crop((0, 0, w, 1)).resize((w, y)), (0, 0))
            image = ImageChops.lighter(image, ImageChops.lighter(a, b))
            reach += step
    return image


def refine(image, expand_by, feather, opacity, invert):
    """Invert first, then shape the visible region, soften its edge and set its gain."""
    if invert:
        image = ImageChops.invert(image)
    if expand_by:
        image = expand(image, round(expand_by))
    if feather:
        image = image.filter(ImageFilter.GaussianBlur(radius=feather))
    if opacity != 1:
        image = image.point([round(i*opacity) for i in range(256)])
    return image


def check(value, bounds, name):
    if type(value) not in (int, float) or not bounds[0] <= value <= bounds[1]:
        raise ValueError(f"{name} must be a number in {bounds[0]}..{bounds[1]}")
    return value


class Controls:
    def __init__(self, keys, expand=0, feather=0, opacity=1, invert=False):
        self.invert = invert
        self.curves = {name: {0: check(value, LIMITS[name], name)}
                       for name, value in (("expand", expand), ("feather", feather), ("opacity", opacity))}
        if not isinstance(keys, list):
            raise ValueError("Expected a JSON array of controls")
        previous = -1
        for key in keys:
            if not isinstance(key, dict) or not set(key)-{"t"} or set(key)-{"t"}-LIMITS.keys():
                raise ValueError("A key needs t and at least one of expand, feather, opacity")
            t = check(key.get("t"), (0, 86400), "t")
            if t <= previous:
                raise ValueError("Key times must increase strictly")
            previous = t
            for name in set(key)-{"t"}:
                self.curves[name][t] = check(key[name], LIMITS[name], name)
        self.times = {name: sorted(values) for name, values in self.curves.items()}

    def value(self, name, t):
        times = self.times[name]
        values = self.curves[name]
        index = bisect_right(times, t)
        if index == 0:
            return values[0]
        if index == len(times):
            return values[times[-1]]
        left, right = times[index-1], times[index]
        return values[left]+(values[right]-values[left])*(t-left)/(right-left)

    def __call__(self, alpha, t):
        return refine(alpha, self.value("expand", t), self.value("feather", t),
                      self.value("opacity", t), self.invert)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="Local video with straight alpha")
    parser.add_argument("--out", "-o", type=Path, required=True, help="Fresh .mov path")
    parser.add_argument("--expand", type=float, default=0, help="Pixels, negative to contract")
    parser.add_argument("--feather", type=float, default=0, help="Gaussian softness in pixels")
    parser.add_argument("--opacity", type=float, default=1, help="Alpha multiplier in 0..1")
    parser.add_argument("--invert", action="store_true", help="Swap visible and transparent first")
    parser.add_argument("--keys", type=Path, help="Optional JSON array of timed control values")
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    try:
        keys = json.loads(args.keys.expanduser().read_text(encoding="utf-8")) if args.keys else []
        controls = Controls(keys, args.expand, args.feather, args.opacity, args.invert)
        print(render_alpha(args.video, args.out, controls, fps=args.fps, require_alpha=True))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
