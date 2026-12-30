"""Read a local series recipe and compare it with a rendered cover."""
from io import BytesIO
import json
import os
from pathlib import Path
import stat

from PIL import Image, ImageDraw, ImageFont, ImageOps

from cover_design import checked_text
import local_fonts
from project import color, number


REQUIRED = ("style", "position", "tilt", "accent", "series")
FIELDS = REQUIRED + ("font",)


def normalize_reference(data):
    """Keep the saved recipe portable and independent of media or font paths."""
    if not isinstance(data, dict) or not set(REQUIRED) <= data.keys() <= set(FIELDS):
        raise ValueError("Use style, position, tilt, accent, series and optionally font")
    if data["style"] not in ("editorial", "bold", "minimal"):
        raise ValueError("Reference style must be editorial, bold or minimal")
    if data["position"] not in ("auto", "top", "bottom"):
        raise ValueError("Reference position must be auto, top or bottom")
    series = data["series"]
    if series != "":
        checked_text(series, 32, "reference series")
    recipe = dict(style=data["style"], position=data["position"],
                  tilt=number(data["tilt"], -12, 12, "reference tilt"),
                  accent=color(data["accent"]).upper(), series=series)
    if "font" in data:
        recipe["font"] = local_fonts.clean({"family": data["font"]})["family"]
    return recipe


def unique_keys(pairs):
    """JSON object_pairs_hook for recipes and decisions with unambiguous fields."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key in cover JSON")
        result[key] = value
    return result


def read_local(path, limit):
    """Keep JSON and image inputs bounded and never follow a leaf symlink."""
    try:
        path = Path(path).expanduser()
    except RuntimeError as error:
        raise ValueError("Choose a local cover file") from error
    if path.is_symlink() or not path.is_file():
        raise ValueError("Choose the original regular file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise ValueError("Expected a regular local file")
        raw = file.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Local file must be at most {limit // 1024} KiB")
    return raw


def load(path):
    """Accept an explicit recipe, a v1 selection, or a previous match report.

    A decision is a style hint here. Selection integrity is checked separately
    when packaging a cover. Never open any path embedded in the reference.
    """
    raw = read_local(path, 256 * 1024)
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    except RecursionError:
        raise ValueError("Cover reference JSON is too deeply nested") from None
    if isinstance(data, dict) and "coverDecisionVersion" in data:
        version = data["coverDecisionVersion"]
        if type(version) is not int or version != 1:
            raise ValueError("Expected a v1 cover decision")
        data = {field: data[field] for field in FIELDS if field in data}
    elif isinstance(data, dict) and "match" in data:
        match = data["match"]
        if not isinstance(match, dict) or not match.get("actual"):
            raise ValueError("Choose a covers.json with an available matched variant")
        data = match["actual"]
    return normalize_reference(data)


def compare_reference(reference, actual=None):
    """Describe setting differences without assigning a visual similarity score."""
    reference = normalize_reference(reference)
    result = dict(reference=reference, actual=None, available=False,
                  differences=[], ignored=list(reference), tiltDelta=None,
                  scope="Layout settings only. Review the image and lettering by eye.")
    if actual is None:
        return result

    actual = normalize_reference(actual)
    ignored = []
    if reference["position"] == "auto":
        ignored.append("position")
    if "font" not in reference or "font" not in actual:
        ignored.append("font")
    # The minimal sticker uses fixed inks. Only this style rotates the text.
    if "minimal" in (reference["style"], actual["style"]):
        ignored.append("accent")
    if reference["style"] == actual["style"] == "minimal":
        result["tiltDelta"] = actual["tilt"] - reference["tilt"]
    else:
        ignored.append("tilt")
    differences = [key for key in FIELDS
                   if key not in ignored and reference[key] != actual[key]]
    result.update(actual=actual, available=True, differences=differences, ignored=ignored)
    return result


def preview(path, image):
    """Fit the supplied still and the rendered variant on one uncropped board."""
    raw = read_local(path, 16 * 1024**2)
    with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as source:
        if (max(source.size) > 8192 or source.width * source.height > 20_000_000
                or getattr(source, "is_animated", False)):
            raise ValueError("Use a still up to 20 megapixels and 8192 pixels per side")
        source.draft("RGB", (864, 864))
        reference = ImageOps.exif_transpose(source)

    board = Image.new("RGB", (1080, 996), "#141518")
    draw = ImageDraw.Draw(board)
    font = ImageFont.truetype(local_fonts.resolve(dict(family="Arial", bold=True)), 32)
    for x, name, photo in ((36, "Reference", reference), (558, "Rendered cover", image)):
        draw.text((x, 50), name, "#FAFAF9", font, anchor="lm")
        draw.rectangle((x, 96, x + 485, 959), "#282A30")
        scale = min(486 / photo.width, 864 / photo.height)
        size = tuple(max(1, round(side * scale)) for side in photo.size)
        tile = photo.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
        origin = x + (486 - tile.width) // 2, 96 + (864 - tile.height) // 2
        board.paste(tile, origin, tile)
    return board
