"""Collect permitted image assets for a Reel Studio project."""

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from hf_still import MAX_BATCH_PIXELS, label, read_still

# Output/anchor root: $REEL_STUDIO_ROOT if set, else the current working directory (your project).
PROJECT_ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()
ASSETS = PROJECT_ROOT / "marketing" / "assets"
GRAPHICS = ASSETS / "graphics"
BRAND = ASSETS / "brand-assets"

# A real browser UA — Simple Icons / Wikimedia / many CDNs 403 a bare urllib agent.
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

SIMPLE_ICONS_CDN = "https://cdn.simpleicons.org"
OPENVERSE_API = "https://api.openverse.org/v1/images/"

# Content-Type -> file extension for images we accept.
CONTENT_TYPE_EXT = {
    "image/svg+xml": "svg",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/avif": "avif",
}
# Magic-byte sniffing as a fallback when Content-Type is missing/wrong.
MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"RIFF", "webp"),   # RIFF....WEBP; good enough combined with the WEBP check below
]


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def slugify(text: str) -> str:
    """lowercase, hyphen-separated, ascii-ish, trimmed to a sane length."""
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text[:60] or "image"


def sniff_ext(data: bytes, content_type: str, url: str) -> str:
    """Best guess at the image extension from Content-Type, magic bytes, then URL suffix."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in CONTENT_TYPE_EXT:
        return CONTENT_TYPE_EXT[ct]
    head = data[:16]
    # SVG is text; sniff for a leading <svg or <?xml.
    if b"<svg" in data[:512].lower() or head.lstrip().lower().startswith(b"<?xml"):
        return "svg"
    for sig, ext in MAGIC:
        if head.startswith(sig):
            if ext == "webp" and b"WEBP" not in data[:16]:
                continue
            return ext
    suffix = Path(urlparse(url).path).suffix.lower().lstrip(".")
    if suffix in {"png", "jpg", "jpeg", "webp", "gif", "svg", "avif"}:
        return "jpg" if suffix == "jpeg" else suffix
    return ""


def looks_like_html(data: bytes) -> bool:
    head = data[:512].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html")


def fetch_bytes(url: str, accept: str = "image/*,*/*", timeout: int = 45):
    """GET a URL with a browser UA. Returns (data, content_type). Dies on network error."""
    if urlparse(url).scheme not in {"https", "http"}:
        die("only HTTP(S) image links are supported")
    req = Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urlopen(req, timeout=timeout) as resp:
            data = resp.read(32 * 1024 * 1024 + 1)
            if len(data) > 32 * 1024 * 1024:
                die("image exceeds 32 MiB")
            return data, resp.headers.get("Content-Type", "")
    except HTTPError as e:
        die(f"HTTP {e.code} fetching {url}")
    except (URLError, TimeoutError) as e:
        die(f"could not fetch {url}: {e}")


def dest_for(brand: bool, dest_rel: str) -> Path:
    if dest_rel:
        d = (ASSETS / dest_rel).resolve()
        # Keep writes inside the asset tree.
        if ASSETS.resolve() not in d.parents and d != ASSETS.resolve():
            die(f"--dest must be inside marketing/assets/ (got {dest_rel})")
        return d
    return BRAND if brand else GRAPHICS


def filename(subject: str, ext: str, brand: bool) -> str:
    subject = slugify(subject)
    if brand:
        # Brand assets are stable -> no date, brand_ prefix.
        return f"brand_{subject}.{ext}"
    date = _dt.date.today().isoformat()  # YYYY-MM-DD at run time
    return f"{date}_gfx_{subject}.{ext}"


def save(data: bytes, subject: str, ext: str, brand: bool, dest_rel: str) -> Path:
    dest = dest_for(brand, dest_rel)
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / filename(subject, ext, brand)
    try:
        with out.open("xb") as target:
            target.write(data)
    except FileExistsError:
        die(f"already exists, choose another --subject: {out}")
    return out.resolve()


# ---- approved local stills -------------------------------------------------

def _private_file(path):
    return open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600))


def _local_path(value):
    if "://" in value:
        raise argparse.ArgumentTypeError("Use a local filesystem path")
    try:
        path = Path(value).expanduser()
        # macOS places aliases for system directories directly under the root.
        if any(parent.is_symlink() for parent in path.absolute().parents if len(parent.parts) > 2):
            raise argparse.ArgumentTypeError("Use a local folder without symlinks")
        return path
    except (OSError, RuntimeError):
        raise argparse.ArgumentTypeError("Check the local path and permissions") from None


def _contact_sheet(folder, rows, kind):
    """Show the whole frame and any transparency, keyed to the exported filenames."""
    from PIL import Image, ImageDraw, ImageFont

    cols = min(3, len(rows))
    sheet = Image.new("RGB", (360 * cols + 16, 280 * ((len(rows) + cols - 1) // cols) + 52), "#10171e")
    draw = ImageDraw.Draw(sheet)
    try:
        title = ImageFont.load_default(size=18)
        font = ImageFont.load_default(size=14)
    except TypeError:  # Pillow 9.1–10.0 has a fixed-size bitmap default.
        title = font = ImageFont.load_default()
    draw.text((16, 16), f"REEL STUDIO   /   {kind.upper()}   /   {len(rows):02}", "#72eac3", font=title)
    for i, row in enumerate(rows):
        x, y = 16 + i % cols * 360, 52 + i // cols * 280
        draw.rectangle((x, y, x + 343, y + 223), fill="#26333e")
        with Image.open(folder / row["file"]) as thumb:
            thumb.thumbnail((344, 224), Image.Resampling.LANCZOS)
            left, top = x + (344 - thumb.width) // 2, y + (224 - thumb.height) // 2
            if row["hasAlpha"]:
                board = Image.new("RGB", thumb.size, "#bec7ce")
                checks = ImageDraw.Draw(board)
                for v in range(0, thumb.height, 12):
                    for u in range(v % 24, thumb.width, 24):
                        checks.rectangle((u, v, u + 11, v + 11), "#e8edf1")
                board.paste(thumb, mask=thumb.getchannel("A"))
                sheet.paste(board, (left, top))
            else:
                sheet.paste(thumb, (left, top))
        draw.text((x, y + 234), row["file"], "#ffffff", font=font)
        size = f'{row["width"]} x {row["height"]} px'
        if row["hasAlpha"]:
            size += "   /   alpha"
        right = x + 344 - draw.textlength(size, font=font)
        draw.text((right, y + 234), size, "#acbecf", font=font)
    with _private_file(folder / "contact-sheet.png") as target:
        sheet.save(target, "PNG")


def do_local(args):
    if len(args.files) > 24:
        raise ValueError("Choose up to 24 local stills with the same source and permissions")
    manifest = dict(version=1, kind=args.kind, rights=args.rights, source=label(args.source),
                    credit=label(args.credit) if args.credit else "", contactSheet="contact-sheet.png",
                    images=[])
    out = args.out
    if out.exists() or out.is_symlink():
        raise ValueError("Choose a new output directory")
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        folder = Path(temp)
        remaining = MAX_BATCH_PIXELS
        for i, source in enumerate(args.files, 1):
            try:
                image, digest, fmt = read_still(source, remaining)
            except ValueError as error:
                raise ValueError(f"Image {i}. {error}") from None
            remaining -= image.width * image.height
            path = folder / f"image-{i:02}.png"
            with image, _private_file(path) as target:
                image.save(target, "PNG")
                manifest["images"].append(dict(file=path.name, width=image.width, height=image.height,
                                               hasAlpha=image.mode == "RGBA", sourceFormat=fmt,
                                               sourceSha256=digest))
            checksum = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024**2), b""):
                    checksum.update(chunk)
            manifest["images"][-1]["sha256"] = checksum.hexdigest()
        _contact_sheet(folder, manifest["images"], args.kind)
        encoded = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        with _private_file(folder / "manifest.json") as target:
            target.write(encoded.encode("utf-8"))
        # Reserve the destination only after all images pass. Link the manifest last.
        out.mkdir(mode=0o700)
        published = []
        try:
            for name in [row["file"] for row in manifest["images"]] + ["contact-sheet.png", "manifest.json"]:
                os.link(folder / name, out / name)
                published.append(out / name)
        except OSError:
            for path in published:
                path.unlink(missing_ok=True)
            out.rmdir()
            raise
    print(encoded, end="")


# ---- online modes ----------------------------------------------------------

def do_url(args) -> "None":
    data, ct = fetch_bytes(args.url)
    if looks_like_html(data):
        die("that URL returned an HTML page, not an image. Open it in a browser, "
            "find the DIRECT image link (right-click > copy image address), and use that.")
    ext = sniff_ext(data, ct, args.url)
    if not ext:
        die("could not tell this is an image (no image Content-Type or signature). "
            "Make sure it's a direct link to a .png/.jpg/.svg/.webp file.")
    subject = args.subject or Path(urlparse(args.url).path).stem or "image"
    out = save(data, subject, ext, args.brand, args.dest)
    print(str(out))


def do_logo(args) -> "None":
    slug = args.slug.strip().lower()
    url = f"{SIMPLE_ICONS_CDN}/{quote(slug)}"
    if args.color:
        url += f"/{args.color.lstrip('#')}"
    req = Request(url, headers={"User-Agent": UA, "Accept": "image/svg+xml,*/*"})
    try:
        with urlopen(req, timeout=30) as resp:
            data = resp.read()
    except HTTPError as e:
        if e.code == 404:
            die(f"'{slug}' is not in Simple Icons. Fall back to `url` mode: search for "
                f"the logo, grab a direct image URL (a Wikimedia Commons SVG is ideal), "
                f"and run: fetch-image.py url \"<URL>\" --subject {slugify(slug)}")
        die(f"HTTP {e.code} fetching {url}")
    except (URLError, TimeoutError) as e:
        die(f"could not reach the Simple Icons CDN: {e}")
    if b"<svg" not in data[:512].lower():
        die("Simple Icons did not return an SVG; try `url` mode with a found URL.")
    subject = args.subject or slug
    out = save(data, subject, "svg", args.brand, args.dest)
    print(str(out))


def do_stock(args) -> "None":
    q = quote(args.query)
    api = f"{OPENVERSE_API}?q={q}&page_size={max(1, args.n)}&license_type=commercial,modification"
    raw, _ = fetch_bytes(api, accept="application/json", timeout=45)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        die("Openverse returned a non-JSON response.")
    results = payload.get("results") or []
    if not results:
        die(f"no Openverse results for '{args.query}'. Try a broader query, or use "
            f"`url` mode with a direct image URL you found.")
    base_subject = args.subject or args.query
    saved = []
    for i, item in enumerate(results[: args.n], start=1):
        img_url = item.get("url")
        if not img_url:
            continue
        data, ct = fetch_bytes(img_url)
        if looks_like_html(data):
            continue
        ext = sniff_ext(data, ct, img_url) or "jpg"
        subject = f"{slugify(base_subject)}-{i:02d}"
        out = save(data, subject, ext, args.brand, args.dest)
        saved.append(out)
        lic = item.get("license", "?")
        lic_ver = item.get("license_version", "")
        creator = item.get("creator", "unknown")
        src = item.get("foreign_landing_url", img_url)
        print(str(out))
        print(f"  license: CC {lic} {lic_ver} | by {creator} | {src}", file=sys.stderr)
    if not saved:
        die("Openverse results could not be downloaded as images.")


def main() -> "None":
    parser = argparse.ArgumentParser(
        description=__doc__,
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    def add_common(p):
        p.add_argument("--subject", default=None,
                       help="short subject for the filename (default: derived)")
        p.add_argument("--brand", action="store_true",
                       help="route to marketing/assets/brand-assets/ with a stable, "
                            "date-less name (use only for your brand's OWN assets)")
        p.add_argument("--dest", default=None,
                       help="override destination, relative to marketing/assets/ "
                            "(e.g. 'graphics' — must stay inside the asset tree)")

    local = sub.add_parser("local", help="prepare approved local stills offline", allow_abbrev=False,
                           description="Import 1–24 stills with one declared source and permission. "
                                       "Check reuse rights and redact private pixels before import.")
    local.add_argument("files", nargs="+", type=_local_path,
                       help="PNG, JPEG or WebP, up to 32 MiB and 24 MP each, 120 MP total")
    local.add_argument("--kind", required=True, choices=("logo", "image", "screenshot"))
    local.add_argument("--rights", required=True, choices=("owned", "licensed", "permitted", "public-domain"))
    local.add_argument("--source", required=True, help="Public source label or clean HTTPS link")
    local.add_argument("--credit", help="Attribution or licence details for every image")
    local.add_argument("--out", required=True, type=_local_path,
                       help="New private folder for PNGs, contact sheet and manifest")

    p_url = sub.add_parser("url", help="download a direct image URL")
    p_url.add_argument("url", help="direct link to an image file")
    add_common(p_url)

    p_logo = sub.add_parser("logo", help="brand mark SVG from the Simple Icons CDN")
    p_logo.add_argument("slug", help="brand slug, e.g. tinder / instagram / apple")
    p_logo.add_argument("--color", default=None,
                        help="hex tint without # (e.g. FF6B6B); default = brand color")
    add_common(p_logo)

    p_stock = sub.add_parser("stock", help="CC-licensed photos from Openverse")
    p_stock.add_argument("query", help="what to search for")
    p_stock.add_argument("--n", type=int, default=3, help="how many to download (default 3)")
    add_common(p_stock)

    args = parser.parse_args()
    if args.mode == "local":
        try:
            return do_local(args)
        except ValueError as error:
            local.error(str(error))
        except (OSError, RuntimeError):
            local.error("Cannot import local files. Check paths, permissions and available space.")
    {"url": do_url, "logo": do_logo, "stock": do_stock}[args.mode](args)


if __name__ == "__main__":
    main()
