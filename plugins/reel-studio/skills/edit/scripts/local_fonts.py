"""Resolve a portable title style against trusted installed faces only."""
import functools
from pathlib import Path
import re

from PIL import ImageFont

from animate import FONTS

# Family names are display data. Never concatenate a project value to a path.
SAFE_FAMILY = re.compile(r"[\w][\w .()-]{0,95}", re.UNICODE)


def clean(raw):
    if not isinstance(raw, dict):
        raise ValueError("titleStyle must be an object")
    family = raw.get("family", "Arial")
    if not isinstance(family, str) or not SAFE_FAMILY.fullmatch(family):
        raise ValueError("Expected an installed font family name")
    bold = raw.get("bold", True)
    if type(bold) is not bool:
        raise ValueError("Expected a boolean for bold")
    result = dict(family=family, bold=bold)
    for field, default in (("outline", .075), ("shadow", 0)):
        value = raw.get(field, default)
        if type(value) not in (int, float) or not 0 <= value <= .25:
            raise ValueError(f"{field} must be a fraction from 0 to 0.25")
        result[field] = value
    return result


def candidates():
    roots = (Path.home()/"Library/Fonts", Path("/Library/Fonts"),
             Path.home()/".local/share/fonts", Path.home()/".fonts")
    for folder in roots:
        if folder.is_dir():
            yield from sorted(folder.glob("*.[to]tf"))[:64]
    base = Path("/System/Library/Fonts/Supplemental")
    for family in ("Arial", "Arial Narrow", "Georgia", "Verdana", "Times New Roman",
                   "Trebuchet MS", "Courier New", "Arial Black", "Impact"):
        for weight in ("", " Bold"):
            yield base/(family + weight + ".ttf")
    for family in ("Sans", "Serif", "SansMono"):
        for weight in ("", "-Bold"):
            yield Path("/usr/share/fonts/truetype/dejavu")/f"DejaVu{family}{weight}.ttf"
    yield from map(Path, FONTS)


@functools.lru_cache(maxsize=1)
def installed():
    faces = {}
    for path in candidates():
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 32*1024**2:
                continue
            family, weight = ImageFont.truetype(str(path), 32).getname()
            if not SAFE_FAMILY.fullmatch(family) or re.search("italic|oblique", weight, re.I):
                continue
            bold = bool(re.search("bold|heavy|black|impact", family+" "+weight, re.I))
            faces.setdefault((family, bold), path)
        except (ValueError, OSError):
            continue
    return faces


def resolve(style):
    faces = installed()
    bold = style["bold"]
    for family in (style["family"], "Arial", "DejaVu Sans"):
        if (family, bold) in faces:
            return str(faces[family, bold])
    fallback = next((p for p in FONTS if Path(p).is_file()), None)
    if not fallback:
        raise ValueError("Install a supported title font such as Arial")
    return fallback
