"""Local typography for 1080 x 1920 covers. All copy fits the central square."""
import math
from pathlib import Path
import unicodedata

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageStat


def checked_text(value, limit, field, multiline=False):
    """Require visible copy. Permit joined emoji, and line breaks in titles."""
    if not isinstance(value, str) or not 1 <= len(value) <= limit:
        raise ValueError(f"Expected 1..{limit} characters for {field}")
    visible = False
    for i, char in enumerate(value):
        if multiline and char in "\r\n":
            continue
        if char == "\u200d" and 0 < i < len(value) - 1:
            if all(c.isprintable() and not c.isspace() for c in (value[i-1], value[i+1])):
                continue
        category = unicodedata.category(char)
        if category[0] == "C" or category in ("Zl", "Zp"):
            raise ValueError(f"Remove control characters or extra line breaks from {field}")
        if category[0] not in "ZM" and char not in "\u2800\u3164\uffa0":
            visible = True
    if not visible:
        raise ValueError(f"Expected visible text for {field}")
    return value


def _font(style, custom=None):
    if custom:
        return str(custom)
    mac, linux = {
        "editorial": ("Georgia", "DejaVuSerif"),
        "bold": ("Impact", "DejaVuSans-Bold"),
        "minimal": ("Arial Bold", "DejaVuSans-Bold"),
    }[style]
    for path in (f"/System/Library/Fonts/Supplemental/{mac}.ttf",
                 f"/usr/share/fonts/truetype/dejavu/{linux}.ttf",
                 "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"):
        if Path(path).is_file():
            return path
    raise ValueError("Install Arial or DejaVu Sans for cover lettering")


def _measure(font, text):
    left, top, right, bottom = font.getbbox(text)
    return right - left, bottom - top


def _wrap(text, font, width):
    lines = []
    for paragraph in text.splitlines():
        line = ""
        for word in paragraph.split():
            test = (line + " " + word).strip()
            if _measure(font, test)[0] <= width:
                line = test
            else:
                if line:
                    lines.append(line)
                line = word
        if line:
            lines.append(line)
    return lines


def _fit(text, path, width, height, limit, spacing):
    # Reflow excessive breaks and split long tokens only as a last resort.
    for split in (False, True):
        lo, hi, best = 18, limit, None
        while lo <= hi:
            size = (lo + hi) // 2
            font = ImageFont.truetype(path, size)
            lines = _wrap(" ".join(text.split()) if split else text, font, width)
            if split:
                fragments = []
                widths = {}
                for line in lines:
                    part = ""
                    for char in line:
                        candidate = part + char
                        if candidate not in widths:
                            widths[candidate] = _measure(font, candidate)[0]
                        if part and widths[candidate] > width:
                            fragments.append(part)
                            part = ""
                        part += char
                    fragments.append(part)
                lines = fragments
            gap = round(size * spacing)
            boxes = [_measure(font, line) for line in lines]
            total = sum(h for w, h in boxes) + gap * (len(lines) - 1)
            if 0 < total <= height and max(w for w, h in boxes) <= width:
                best = font, lines, gap, total
                lo = size + 1
            else:
                hi = size - 1
        if best:
            return best
    raise ValueError("Shorten the cover text or remove line breaks")


def _area(style, face, position):
    left, top, right, bottom = 84, 500, 996, 1420
    if position != "auto":
        return left, top, right, bottom, position == "top"
    above = style == "minimal"
    if face:
        x, y, w, h = face["box"]
        high = min(bottom, round(y * 1920) - 45)
        low = max(top, round((y + h) * 1920) + 45)
        room = high - top, bottom - low
        if max(room) >= 300:
            above = room[0] > room[1]
            if above:
                bottom = high
            else:
                top = low
        elif max(x, 1 - x - w) > .52:
            if x > .52:
                right = round(x * 1080) - 40
            else:
                left = round((x + w) * 1080) + 40
        else:
            # Very tight portraits can fill the whole safe crop. Keep copy
            # compact and as far from the eyes as the crop permits.
            above = y + .4 * h > .54
            if above:
                bottom = top + max(300, room[0])
            else:
                top = bottom - max(300, room[1])
    return left, top, right, bottom, above


def _shade(photo, top, bottom, color):
    # Smooth falloff above and below the copy, leaving the photograph visible.
    mask = Image.new("L", (1, photo.height))
    alpha = []
    for y in range(photo.height):
        t = min(1, max(top - y, y - bottom, 0) / 550)
        alpha.append(round(177 * (1 - t*t*(3 - 2*t))))
    mask.putdata(alpha)
    return Image.composite(Image.new("RGB", photo.size, color), photo.convert("RGB"),
                           mask.resize(photo.size))


def _sticker(photo, area, text, path, tilt, choose_backdrop):
    """Tilt a single outlined label. Reserve the projected diagonal before fitting."""
    left, top, right, bottom, above = area
    width, height = right - left, min(bottom - top, 430)
    # Allow for the opposite side's projection, up to 10px of outline per
    # side and integer rounding when expanding the rotated image.
    sine = math.sin(math.radians(abs(tilt)))
    font, lines, gap, total = _fit(text, path, width - math.ceil(sine * height) - 24,
                                  height - math.ceil(sine * width) - 24, 152, .22)
    stroke = max(1, round(font.size / 16))
    widths = [_measure(font, line)[0] for line in lines]
    layer = Image.new("RGBA", (max(widths) + 2 * stroke, total + 2 * stroke))
    draw = ImageDraw.Draw(layer)
    y = stroke
    for line, w in zip(lines, widths):
        dx, dy, _, base = font.getbbox(line)
        draw.text(((layer.width - w) // 2 - dx, y - dy), line, font=font,
                  fill="white", stroke_width=stroke, stroke_fill=(12, 14, 17))
        y += base - dy + gap
    layer = layer.rotate(tilt, Image.Resampling.BICUBIC, expand=True)
    result = photo.convert("RGB")
    x = left + (width - layer.width) // 2
    y = top if above else bottom - layer.height
    if choose_backdrop:
        # With no face to protect, prefer a less busy backdrop.
        def contrast(row):
            crop = photo.crop((x, row, x + layer.width, row + layer.height))
            return ImageStat.Stat(crop.convert("L")).stddev[0]
        y = min((top, bottom - layer.height), key=contrast)
    origin = x, y
    result.paste(layer, origin, layer)
    return result, "top" if y == top else "bottom", font.getname()[0]


def _badge_font(series, width):
    path = _font("minimal")
    for size in range(35, 7, -1):
        font = ImageFont.truetype(path, size)
        w, h = _measure(font, series)
        if 0 < w <= width and 0 < h <= 40:
            return font
    raise ValueError("Shorten the series name to fit the cover")


def render_layout(image, style, title, series, accent, font, face=None, *,
                  position="auto", tilt=6, sticker=""):
    """Return the RGB cover and the applied placement, rotation and headline."""
    if image.size != (1080, 1920):
        raise ValueError("Expected a 1080 x 1920 photo")
    checked_text(title, 72, "title", multiline=True)
    if series:
        checked_text(series, 32, "series")
    if sticker:
        checked_text(sticker, 72, "sticker")
    if position not in ("auto", "top", "bottom") or not -12 <= tilt <= 12:
        raise ValueError("Choose auto, top or bottom and a tilt between -12 and 12")
    area = _area(style, face, position)
    if style == "minimal":
        text = sticker.strip() or (series or "").strip() or title
        result, placement, family = _sticker(image, area, text, _font(style, font), tilt,
                                             position == "auto" and not face)
        return result, dict(position=placement, tilt=tilt, text=text, font=family)
    left, top, right, bottom, above = area
    width = right - left
    bold = style == "bold"
    color = ImageColor.getrgb(accent)
    white = (255, 251, 240) if style == "editorial" else (255, 255, 255)
    ink = (6, 12, 21)
    series = " ".join((series or "").upper().split())
    header = 74 if series else (0 if bold else 46)
    strip = 44 if bold else 0
    limit, height, spacing = (245, 585, .1) if bold else (192, 530, .16)
    text = title.upper() if bold else title
    heading, lines, gap, total = _fit(
        text, _font(style, font), width - strip,
        min(height, bottom - top - header - strip), limit, spacing)
    total += header + strip
    y = top if above else bottom - total
    result = _shade(image, y, y + total, ink)
    draw = ImageDraw.Draw(result)

    def label(text, face_font, x, row, fill):
        dx, dy = face_font.getbbox(text)[:2]
        draw.text((x - dx, row - dy), text, font=face_font, fill=fill)

    if series:
        badge = _badge_font(series, width - 116)
        w, h = _measure(badge, series)
        if bold:
            x = left + 63
            for edge in (left, left + 23):
                draw.polygon([(edge, y + 39), (edge + 12, y), (edge + 27, y),
                              (edge + 15, y + 39)], color)
        else:
            x = left
            draw.line((left + w + 28, y + 20, right, y + 20), color, 4)
        label(series, badge, x, y + 20 - h // 2, white)
    elif not bold:
        draw.rectangle((left, y, left + 100, y + 7), color)
    y += header
    for i, line in enumerate(lines):
        w, h = _measure(heading, line)
        x = left
        fill = white
        if bold and i == len(lines) - 1:
            draw.rectangle((x, y, x + w + strip, y + h + strip), color)
            x += strip // 2
            y += strip // 2
            red, green, blue = color
            fill = ink if .299*red + .587*green + .114*blue > 135 else white
        label(line, heading, x, y, fill)
        y += h + gap
    return result, dict(position="top" if above else "bottom", tilt=0, text=text,
                        font=heading.getname()[0])


def render(image, style, title, series, accent, font, face=None, **options):
    """Return just the cover, using an optional top-left normalized face box."""
    return render_layout(image, style, title, series, accent, font, face, **options)[0]
