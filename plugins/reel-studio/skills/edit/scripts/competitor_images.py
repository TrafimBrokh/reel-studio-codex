"""Preview or fetch approved Instagram research stills into a private media manifest."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
import warnings

from rank_outliers import load_posts


MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_IMAGES = 60
FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
CDN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:cdninstagram\.com|fbcdn\.net)")


def image_host(url):
    """Return a permitted hostname or None. Never print a signed path or query."""
    if (not isinstance(url, str) or len(url) > 8192 or not url.isascii()
            or not url.isprintable() or any(c in url for c in " #\\")):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.netloc.lower()
    if (parts.scheme == "https" and len(host) <= 253 and CDN.fullmatch(host)
            and re.fullmatch(r"(?:/[a-zA-Z0-9._~-]+)+\.(?:jpe?g|png|webp)", parts.path, re.I)
            and not {".", ".."}.intersection(parts.path.split("/"))):
        return host
    return None


def post_type(post):
    if not isinstance(post, dict) or not isinstance(post.get("type"), str):
        return ""
    if any(post.get(field) for field in ("videoUrl", "video_url", "videoDuration", "isVideo", "is_video",
                                         "videoVersions", "video_versions", "videoViewCount", "videoPlayCount")):
        return ""
    for key in ("productType", "product_type", "mediaType", "media_type"):
        value = post.get(key)
        if value == 2 or (isinstance(value, str) and value.lower() in ("2", "clips", "igtv", "reel", "video")):
            return ""
    link = post.get("url")
    if isinstance(link, str) and re.search(r"/(?:reels?|tv)/", link.split("?")[0], re.I):
        return ""
    return post["type"].lower()


def stills(post):
    """Exclude the entire row when a missing or mixed slide would distort the sequence."""
    kind = post_type(post)
    if kind in ("image", "photo") and not post.get("childPosts"):
        return [post.get("displayUrl")]
    if kind in ("sidecar", "carousel"):
        # A parent displayUrl can be a video poster. Never use it as a fallback.
        children = post.get("childPosts", post.get("images"))
        if isinstance(children, list) and 1 <= len(children) <= 20:
            if "childPosts" not in post:
                return children
            if all(post_type(child) in ("image", "photo") and not child.get("childPosts") for child in children):
                return [child.get("displayUrl") for child in children]
    return []


def image_urls(row):
    """Return all permitted slide URLs in source order, or reject the whole post."""
    urls = stills(row)
    if not urls or not all(image_host(url) for url in urls):
        raise ValueError("No complete, supported sequence of direct stills.")
    return list(urls)


def plan(dataset, rows):
    if not dataset.is_file() or dataset.suffix.lower() != ".json" or dataset.stat().st_size > MAX_BYTES:
        raise ValueError("Use a local Apify JSON dataset up to 8 MiB.")
    try:
        posts = load_posts(dataset)
    except (ValueError, RecursionError):
        raise ValueError("Expected a JSON array or an items/posts array.") from None
    if (not rows or len(rows) > MAX_IMAGES or len(set(rows)) != len(rows)
            or any(not 1 <= row <= min(999999, len(posts)) for row in rows)):
        raise ValueError("Select 1–60 distinct, 1-based dataset rows.")
    selected, requests, excluded = {}, [], []
    for row in rows:
        try:
            urls = image_urls(posts[row - 1])
        except ValueError as exc:
            excluded.append(dict(row=row, reason=str(exc)))
            continue
        if len(requests) + len(urls) > MAX_IMAGES:
            raise ValueError("Select at most 60 images per run.")
        selected[row] = urls
        requests.extend(dict(row=row, slide=i, host=image_host(url)) for i, url in enumerate(urls, 1))
    return selected, dict(requests=requests, excluded=excluded)


def fetch(url):
    """Use pinned public addresses and direct TLS. No cookies, auth headers or redirects."""
    from stream_import import _response

    host = image_host(url)
    if not host:
        raise ValueError
    parts = urlsplit(url)
    route = parts.path + ("?" + parts.query if parts.query else "")
    with _response(host, route, headers={"Accept": ", ".join(FORMATS)}) as response:
        mime = (response.getheader("Content-Type") or "").split(";")[0].strip().lower()
        length = response.getheader("Content-Length")
        if mime not in FORMATS:
            raise ValueError
        if length is not None and (not re.fullmatch("[0-9]{1,10}", length) or not 0 < int(length) <= MAX_BYTES):
            raise ValueError
        data = response.read(MAX_BYTES + 1)
        if not 0 < len(data) <= MAX_BYTES or (length is not None and len(data) != int(length)):
            raise ValueError
    return data, FORMATS[mime]


def sanitize(data, fmt):
    """Decode only the declared static format, apply orientation, and discard metadata."""
    from PIL import Image, ImageOps

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            with Image.open(io.BytesIO(data), formats=[fmt]) as im:
                if (max(im.size) > 8192 or im.width * im.height > MAX_PIXELS
                        or im.format != fmt or getattr(im, "n_frames", 1) != 1):
                    raise ValueError
                im.verify()
            with Image.open(io.BytesIO(data), formats=[fmt]) as im:
                upright = ImageOps.exif_transpose(im)
                frame = Image.new("RGB", upright.size, "white")
                if "A" in upright.getbands() or "transparency" in upright.info:
                    rgba = upright.convert("RGBA")
                    frame.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    frame.paste(upright.convert("RGB"))
                return frame
        except Exception:
            # Decoders may include arbitrary embedded text in exceptions.
            raise ValueError("Invalid image.") from None


def private(path):
    return open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600))


def save_media(selected, report, out):
    out.mkdir(mode=0o700, parents=True)
    media = {}
    attempted = []
    for row, urls in selected.items():
        with tempfile.TemporaryDirectory(dir=out) as stage:
            slides = []
            for i, url in enumerate(urls, 1):
                attempted.append(dict(row=row, slide=i, host=image_host(url)))
                try:
                    image = sanitize(*fetch(url))
                except (OSError, ValueError):
                    report["excluded"].append(dict(row=row, slide=i, reason="Transfer or validation failed."))
                    break
                name = f"row-{row}-slide-{i:02d}.jpg"
                with image, private(Path(stage) / name) as stream:
                    image.save(stream, format="JPEG", quality=92)
                slides.append(name)
            else:
                for name in slides:
                    os.link(Path(stage) / name, out / name)
                media[str(row)] = {"slides": slides}
    with private(out / "media.json") as stream:
        stream.write((json.dumps(media, indent=2) + "\n").encode())
    report.update(manifest="media.json", requests=attempted, saved_rows=[int(row) for row in media])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--dataset", type=Path, required=True, help="Local Apify Instagram JSON export")
    parser.add_argument("--rows", nargs="+", type=int, required=True, help="1-based dataset row numbers")
    parser.add_argument("--out", type=Path, required=True, help="Fresh private output folder")
    parser.add_argument("--execute", action="store_true", help="Fetch only after explicit user approval")
    args = parser.parse_args(argv)
    try:
        selected, report = plan(args.dataset, args.rows)
        if args.execute:
            save_media(selected, report, args.out)
    except FileExistsError:
        parser.error("Choose a fresh --out directory.")
    except OSError:
        parser.error("Check the local dataset and output folder.")
    except ImportError:
        parser.error("Image downloads require Pillow and Reel Studio scripts.")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(dict(preview=not args.execute, **report), indent=2))


if __name__ == "__main__":
    main()
