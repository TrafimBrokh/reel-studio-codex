"""Show two spoken percentages as endpoints on one fixed 0–100 scale."""

from math import hypot

from PIL import Image, ImageColor, ImageDraw

from hf_design import fit_size


# Draw at twice the design resolution for smooth circles and diagonals.
_BOX = [100, 560, 880, 710]
_TOP, _BOTTOM = 100, 1300
_LEFT, _RIGHT = 400, 1360


def _grid(draw, muted):
    for step in range(11):
        y = _BOTTOM - step * 120
        major = step % 5 == 0
        draw.line((48, y, 1712, y), muted + (110 if major else 55,), 4 if major else 2)
        for x in (48, 1664):
            draw.line((x, y, x + 48, y), muted + (245 if major else 150,), 6)
    for x in (_LEFT, _RIGHT):
        draw.line((x, _TOP, x, _BOTTOM), muted + (125,), 4)


def _marker(draw, x, y, color):
    # A zero reading retains a marker on the baseline, with no filled column.
    if y < _BOTTOM:
        draw.rectangle((x - 72, y, x + 72, _BOTTOM), color + (50,))
        draw.line((x, y, x, _BOTTOM), color + (180,), 8)
        draw.line((x - 72, _BOTTOM, x + 72, _BOTTOM), color, 8)
    draw.ellipse((x - 74, y - 74, x + 74, y + 74), color + (48,), color, 6)
    draw.ellipse((x - 34, y - 34, x + 34, y + 34), color)


def _connect(draw, start, end, accent):
    # The dashes link only the two observations, without intermediate data points.
    dx, dy = _RIGHT - _LEFT, end - start
    length = hypot(dx, dy)
    for distance in range(90, round(length) - 90, 60):
        a = distance / length
        b = min(distance + 34, length - 90) / length
        draw.line((_LEFT + dx * a, start + dy * a, _LEFT + dx * b, start + dy * b),
                  accent, 10)
    _marker(draw, _RIGHT, end, accent)


def layers(beats, values, colors, *, folder):
    """Write transparent artwork to the private staging folder, keeping text editable."""
    if len(beats) != 2 or len(values) != 2 or not all(0 <= v <= 100 for v in values):
        raise ValueError("Progress needs two percentages from 0 to 100")
    start, end = (round(_BOTTOM - v * (_BOTTOM - _TOP) / 100) for v in values)
    accent = ImageColor.getrgb(colors["accent"])
    result = []
    for name, cue, motion in (("grid", 0, "cut"), ("start", beats[0]["cue"], "fade"),
                              ("path", beats[1]["cue"], "wipe")):
        image = Image.new("RGBA", (1760, 1420))
        draw = ImageDraw.Draw(image)
        if name == "grid":
            _grid(draw, ImageColor.getrgb(colors["muted"]))
        elif name == "start":
            _marker(draw, _LEFT, start, ImageColor.getrgb(colors["ink"]))
        else:
            _connect(draw, start, end, accent)
        file = f"progress-{name}.png"
        with (folder / file).open("xb") as stream:
            image.resize(_BOX[2:], Image.Resampling.LANCZOS).save(stream, "PNG")
        result.append(dict(kind="image", file=file, box=_BOX.copy(), cue=cue, motion=motion,
                           credit="Generated from the two spoken percentages"))

    size = min(fit_size(beat["text"], 420, 200, 156) for beat in beats)
    for x, key, beat in zip((_LEFT, _RIGHT), ("ink", "accent"), beats):
        result.append(dict(kind="text", text=beat["text"].rstrip(".,!?:;"), size=size, color=colors[key],
                           box=[x // 2 - 110, 322, 420, 200], cue=beat["cue"], motion="rise"))
    return result
