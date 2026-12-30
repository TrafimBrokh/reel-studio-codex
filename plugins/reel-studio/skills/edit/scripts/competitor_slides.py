"""Make numbered visual evidence from an ordered list of local carousel stills."""
import math
import os
from pathlib import Path
import re
import warnings

from PIL import Image, ImageDraw, ImageFont, ImageOps

from animate import FONTS


_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
_WIDTH, _HEIGHT, _GAP, _LABEL = 320, 400, 12, 36


def _preview(path):
    kind = _FORMATS.get(path.suffix.lower()) if isinstance(path, Path) else None
    if not kind or path.is_symlink() or not path.is_file() or path.stat().st_size > 24 * 1024**2:
        raise ValueError
    with path.open("rb") as stream, warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            with Image.open(stream, formats=[kind]) as source:
                if (source.format != kind or getattr(source, "n_frames", 1) != 1
                        or max(source.size) > 8192 or source.width * source.height > 24_000_000):
                    raise ValueError
                source.verify()
            stream.seek(0)
            with Image.open(stream, formats=[kind]) as source:
                pixels = source
                if source.mode == "I;16":
                    # Preserve the tonal range of 16-bit greyscale PNGs.
                    pixels = source.point(lambda p: p / 257).convert("L")
                    if "transparency" in source.info:
                        pixels.info["transparency"] = source.info["transparency"] // 257
                if pixels.mode == "P" or "transparency" in pixels.info:
                    pixels = pixels.convert("RGBA")
                pixels.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
                upright = ImageOps.exif_transpose(pixels)
        except Exception:
            # Decoders may include private paths or untrusted metadata in errors.
            raise ValueError("Invalid slide.") from None
    # Copy pixels onto a fresh canvas. Keep no input EXIF, comments, profiles or filenames.
    clean = Image.new("RGB", upright.size, "white")
    if "A" in upright.getbands():
        rgba = upright.convert("RGBA")
        clean.paste(rgba, mask=rgba.getchannel("A"))
    else:
        clean.paste(upright.convert("RGB"))
    return clean


def _save(image, target):
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            image.save(stream, format="JPEG", quality=92, subsampling=0)
    except (OSError, ValueError):
        target.unlink(missing_ok=True)
        raise
    return target.name


def slides(paths, out, stem):
    """Keep the supplied order and leave gaps in place when a slide is unavailable."""
    if not isinstance(paths, (tuple, list)) or not 1 <= len(paths) <= 20:
        return dict(sheet=None, note="Supply 1 to 20 local slides in order.", samples=[])
    if (not isinstance(stem, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", stem)
            or out.is_symlink() or not out.is_dir()):
        return dict(sheet=None, note="Use a safe name and a private output directory.", samples=[])

    cols = min(4, math.ceil(math.sqrt(len(paths))))
    rows = math.ceil(len(paths) / cols)
    width, height = _WIDTH + _GAP, _HEIGHT + _LABEL + _GAP
    sheet = Image.new("RGB", (cols * width + _GAP, rows * height + _GAP), "#10171e")
    draw = ImageDraw.Draw(sheet)
    face = next((f for f in FONTS if Path(f).is_file()), None)
    font = ImageFont.truetype(face, 19) if face else ImageFont.load_default()
    samples = []
    for index, path in enumerate(paths, 1):
        x = _GAP + (index - 1) % cols * width
        y = _GAP + (index - 1) // cols * height
        draw.rectangle((x, y, x + _WIDTH - 1, y + _HEIGHT - 1), fill="#1e2b37")
        sample = dict(index=index, file=None, note=None)
        samples.append(sample)
        try:
            image = _preview(path)
            sample["file"] = _save(image, out / f"{stem}-slide-{index:02}.jpg")
            image.thumbnail((_WIDTH, _HEIGHT), Image.Resampling.LANCZOS)
            sheet.paste(image, (x + (_WIDTH - image.width) // 2, y + (_HEIGHT - image.height) // 2))
        except FileExistsError:
            sample["note"] = "Existing slide copy left unchanged."
        except (OSError, ValueError):
            sample["note"] = ("Slide unavailable. Check the output directory and use a still JPEG, "
                              "PNG or WebP up to 24 MiB, 24 MP and 8192 pixels per side.")
        label = f"Slide {index:02}" + ("   Unavailable" if sample["note"] else "")
        draw.text((x, y + _HEIGHT + 7), label, font=font, fill="#72eac3")

    missing = sum(item["file"] is None for item in samples)
    if missing == len(paths):
        return dict(sheet=None, note="No slides available for review.", samples=samples)
    try:
        name = _save(sheet, out / f"{stem}-slides.jpg")
    except (OSError, ValueError):
        return dict(sheet=None, note="Slide sheet unavailable. Check for an existing file.", samples=samples)
    note = f"{missing} of {len(paths)} slides unavailable." if missing else None
    return dict(sheet=name, note=note, samples=samples)
