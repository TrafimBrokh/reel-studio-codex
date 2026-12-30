"""Local typography for 1080 x 1920 covers. All copy fits the central square."""
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageStat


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
                for line in lines:
                    part = ""
                    for char in line:
                        if part and _measure(font, part + char)[0] > width:
                            fragments.append(part)
                            part = ""
                        part += char
                    fragments.append(part)
                lines = fragments
            gap = round(size * spacing)
            boxes = [_measure(font, line) for line in lines]
            total = sum(h for w, h in boxes) + gap * (len(lines) - 1)
            if total <= height and max(w for w, h in boxes) <= width:
                best = font, lines, gap, total
                lo = size + 1
            else:
                hi = size - 1
        if best:
            return best
    raise ValueError("Shorten the cover text or remove line breaks")


def _area(style, face):
    left, top, right, bottom = 84, 500, 996, 1420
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


def _sticker(photo, area, text, path, avoid_face):
    """Tilt a single outlined label. Reserve the projected diagonal before fitting."""
    left, top, right, bottom, above = area
    width, height = right - left, min(bottom - top, 430)
    # sin(6 degrees) < .105. Allow room for up to 10px of outline per side.
    font, lines, gap, total = _fit(text, path, width - round(.105 * height) - 24,
                                  height - round(.105 * width) - 24, 152, .22)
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
    layer = layer.rotate(6, Image.Resampling.BICUBIC, expand=True)
    result = photo.convert("RGB")
    x = left + (width - layer.width) // 2
    y = top if above else bottom - layer.height
    if not avoid_face:
        # With no face to protect, prefer a less busy backdrop.
        def contrast(row):
            crop = photo.crop((x, row, x + layer.width, row + layer.height))
            return ImageStat.Stat(crop.convert("L")).stddev[0]
        y = min((top, bottom - layer.height), key=contrast)
    origin = x, y
    result.paste(layer, origin, layer)
    return result


def _badge_font(series, width):
    path = _font("minimal")
    for size in range(35, 7, -1):
        font = ImageFont.truetype(path, size)
        w, h = _measure(font, series)
        if w <= width and h <= 40:
            return font
    raise ValueError("Shorten the series name to fit the cover")


def render(image, style, title, series, accent, font, face=None):
    """Return a new RGB image, using an optional top-left normalized face box."""
    if image.size != (1080, 1920) or not title.strip():
        raise ValueError("Expected a 1080 x 1920 photo and a non-empty title")
    area = _area(style, face)
    if style == "minimal":
        return _sticker(image, area, (series or "").strip() or title, _font(style, font), bool(face))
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
    heading, lines, gap, total = _fit(
        title.upper() if bold else title, _font(style, font), width - strip,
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
    return result
