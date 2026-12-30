"""Shared validation for explicitly approved local raster stills and source notes."""
import hashlib
import io
import os
import stat
import warnings
from pathlib import Path
from urllib.parse import urlparse

STILL_FORMATS = {".png": "PNG", ".jpeg": "JPEG", ".jpg": "JPEG", ".webp": "WEBP"}
MAX_STILL_BYTES = 32 * 1024**2
MAX_PIXELS = 24_000_000
MAX_BATCH_PIXELS = 120_000_000


def label(text: str) -> str:
    """Keep provenance as plain data and reject URL credentials and query strings."""
    if not isinstance(text, str) or not text.strip() or len(text) > 500 or not text.isprintable():
        raise ValueError("Use one printable line of 1–500 characters for source or credit")
    for word in text.split():
        if word != "/" and word.lower().startswith(("/", "~/", "./", "../", "file:", "data:", "javascript:")):
            raise ValueError("Use a public source label or clean HTTPS link")
        if "://" in word:
            try:
                url = urlparse(word)
                clean = (url.scheme == "https" and url.hostname and url.username is None
                         and url.port in (None, 443) and not url.params
                         and not any(c in word for c in "?#\\") and word.count("://") == 1)
            except ValueError:
                clean = False
            if not clean:
                raise ValueError("Use public HTTPS links without credentials, queries or fragments")
    return text.strip()


def read_still(path: Path, remaining: int = MAX_BATCH_PIXELS):
    """Return oriented RGB(A) pixels, the source SHA-256 and the decoded format."""
    from PIL import Image, ImageOps

    fmt = STILL_FORMATS.get(path.suffix.lower())
    if not fmt or path.is_symlink() or not path.is_file():
        raise ValueError("Choose regular local PNG, JPEG or WebP files without symlinks")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_STILL_BYTES:
            raise ValueError("Choose a non-empty image up to 32 MiB")
        raw = stream.read(MAX_STILL_BYTES + 1)
        if len(raw) != info.st_size:
            raise ValueError("The image changed during import")
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(raw), formats=[fmt]) as original:
                if (original.width * original.height > min(MAX_PIXELS, remaining)
                        or getattr(original, "n_frames", 1) != 1 or original.format != fmt):
                    raise ValueError
                original.verify()
            with Image.open(io.BytesIO(raw), formats=[fmt]) as original:
                oriented = ImageOps.exif_transpose(original)
                alpha = "A" in oriented.getbands() or "transparency" in oriented.info
                image = oriented.convert("RGBA" if alpha else "RGB")
                image.info.clear()
        except Exception:
            # Codec and EXIF exceptions may echo arbitrary bytes from an input file.
            raise ValueError("Check format and extension. Use single-frame PNG, JPEG or WebP "
                             "up to 24 MP per image and 120 MP per batch.") from None
    return image, hashlib.sha256(raw).hexdigest(), fmt
