"""Small CSS and type primitives shared by the five HyperFrames layouts."""

from functools import lru_cache
from html import escape
from pathlib import Path

from PIL import ImageFont
from animate import FONTS


@lru_cache(maxsize=32)
def _font(size):
    path = next((p for p in FONTS if Path(p).is_file()), None)
    if not path:
        raise ValueError("Install Arial Bold or DejaVu Sans Bold to measure text")
    return ImageFont.truetype(path, size)


def fit_size(value, width, height, size):
    """Fit bold local type with a margin for browser and Pillow metric differences."""
    value = str(value)
    size = int(min(size, height * .9, width * 94 / max(1, _font(100).getlength(value))))
    while size >= 18:
        left, top, right, bottom = _font(size).getbbox(value)
        if right-left <= width*.96 and bottom-top <= height*.95:
            return size
        size -= 1
    raise ValueError(f"Shorten this line to fit the safe area: {value!r}")


def _box(x, y, width, height):
    return f'position:absolute;left:{x}px;top:{y}px;width:{width}px;height:{height}px;'


def label(value, x, y, width, height, size, *, color="var(--ink)", align="left"):
    size = fit_size(value, width, height, size)
    return (f'<div style="{_box(x, y, width, height)}font-size:{size}px;line-height:{height}px;'
            f'color:{color};text-align:{align};white-space:nowrap">{escape(str(value))}</div>')


def panel(content, x, y, width, height, *, cue=0, style=""):
    return (f'<div class="reveal" style="{_box(x, y, width, height)}animation-delay:{cue}s;'
            f'{style}">{content}</div>')


def heading(title):
    """Balance a headline over two lines only when it would otherwise be small."""
    wide = _font(100).getlength
    if wide(title) < 1240 or " " not in title:
        return label(title, 0, 0, 880, 205, 103)
    options = [(title[:i], title[i+1:]) for i, ch in enumerate(title) if ch == " "]
    lines = min(options, key=lambda pair: max(map(wide, pair)))
    size = min(fit_size(line, 880, 100, 88) for line in lines)
    return "".join(label(line, 0, y, 880, 100, size) for line, y in zip(lines, (0, 98)))
