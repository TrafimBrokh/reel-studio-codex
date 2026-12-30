"""Side-by-side mobile cover previews with unobstructed center crops."""
from PIL import Image, ImageDraw, ImageFont, ImageOps

from local_fonts import resolve


def preview(variants, accent):
    """One column per (style, portrait image, seconds), at equal thumbnail scales."""
    if not 1 <= len(variants) <= 3:
        raise ValueError("Expected one to three covers")
    rows = (("9:16", "Full cover", 576), ("3:4", "Profile crop", 432),
            ("1:1", "Square crop", 324))
    margin, gap, tile = 36, 18, 324
    width = 2 * margin + (tile + gap) * len(variants) - gap
    top, label = 168, 80
    height = top + sum(label + h + margin for _, _, h in rows)
    sheet = Image.new("RGB", (width, height), "#141518")
    draw = ImageDraw.Draw(sheet)
    bold = ImageFont.truetype(resolve(dict(family="Arial", bold=True)), 34)
    regular = ImageFont.truetype(resolve(dict(family="Arial", bold=False)), 28)
    ink, muted = "#FAFAF9", "#C6C9D0"
    for i, (style, _, seconds) in enumerate(variants):
        x = margin + i * (tile + gap)
        draw.rectangle((x, margin, x + tile - 1, margin + 6), fill=accent)
        name = " ".join(style.replace("-", " ").replace("_", " ").split()).title()
        if bold.getlength(name) > tile:
            name = name[:24]
            while bold.getlength(name + "...") > tile:
                name = name[:-1]
            name += "..."
        draw.text((x, 72), name, ink, bold, anchor="lt")
        draw.text((x, 120), f"{seconds:.2f} s", muted, regular, anchor="lt")

    y = top
    for ratio, caption, h in rows:
        draw.line((margin, y, width - margin - 1, y), fill="#42454B", width=2)
        draw.text((margin, y + label // 2), ratio, ink, bold, anchor="lm")
        draw.text((width - margin, y + label // 2), caption, muted, regular, anchor="rm")
        y += label
        for i, (_, image, _) in enumerate(variants):
            crop = ImageOps.fit(image, (tile, h), method=Image.Resampling.LANCZOS)
            sheet.paste(crop, (margin + i * (tile + gap), y))
        y += h + margin
    return sheet
