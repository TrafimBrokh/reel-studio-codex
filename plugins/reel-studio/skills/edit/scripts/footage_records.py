"""Validate offline footage sidecars and bind them to adjacent local media."""
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys


ID = re.compile(r"[0-9]{8}-([a-z0-9][a-z0-9-]{0,59})-[0-9a-f]{12}")
CATEGORIES = ("broll", "talking-head", "demo", "screen", "product", "location",
              "reaction", "other", "study")
FOLDERS = {"video": "_inbox", "reference": "reference-clips"}
REQUIRED = {"version", "id", "subject", "kind", "category", "tags", "title", "creator",
            "views", "note", "url", "rights", "permission", "file", "sha256", "bytes",
            "duration", "width", "height"}
OPTIONAL = {"sourceHash", "sourceAudio", "labels", "moments"}
MAX_JSON = 1024 * 1024


def _text(value, limit, field, *, required=False):
    if (not isinstance(value, str) or len(value) > limit or not value.isprintable()
            or (required and not value.strip())):
        raise ValueError(f"Expected printable {field} up to {limit} characters")
    return value.strip()


def _terms(values, name, count, limit):
    if not isinstance(values, list) or len(values) > count:
        raise ValueError(f"Expected a list of up to {count} {name}")
    result = []
    for value in values:
        term = " ".join(_text(value, limit, name, required=True).casefold().split())
        if len(term) > limit:
            raise ValueError(f"Choose shorter {name}")
        if term not in result:
            result.append(term)
        elif name == "tags":
            raise ValueError("Choose distinct tags")
    return result


def _seconds(value):
    return (type(value) is float and math.isfinite(value)
            or type(value) is int and value <= sys.maxsize)


def _moments(values, duration):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("Expected up to 100 moments")
    result = []
    for item in values:
        if not isinstance(item, dict) or set(item) != {"start", "end", "label"}:
            raise ValueError("Expected start, end and label for each moment")
        start, end = item["start"], item["end"]
        if (duration is None or not _seconds(start) or not _seconds(end)
                or not 0 <= start < end <= duration):
            raise ValueError("Keep each moment within the recorded duration")
        label = _text(item["label"], 500, "moment label", required=True)
        result.append(dict(start=start, end=end, label=label))
    return result


def validate(record):
    """Return a normalized copy. Sidecar text is descriptive data only."""
    if (not isinstance(record, dict) or not REQUIRED <= record.keys() <= REQUIRED | OPTIONAL
            or type(record["version"]) is not int or record["version"] != 1):
        raise ValueError("Expected a complete v1 footage record")
    row = record.copy()
    match = isinstance(row["id"], str) and ID.fullmatch(row["id"])
    if not match or match[1] != row["subject"]:
        raise ValueError("Invalid footage ID or subject")
    category = _text(row["category"], 50, "category").casefold()
    study = row["kind"] == "reference"
    if (row["kind"] not in ("video", "reference") or category not in CATEGORIES
            or study != (category == "study")):
        raise ValueError("Use the study category only for references and a footage category for video")
    row["category"] = category
    row["tags"] = _terms(row["tags"], "tags", 20, 50)
    if "labels" in row:
        row["labels"] = _terms(row["labels"], "labels", 100, 100)
    for field, limit in (("title", 200), ("creator", 120), ("note", 500), ("permission", 500)):
        row[field] = _text(row[field], limit, field)
    views = row["views"]
    if views is not None and (type(views) is not int or not 0 <= views <= sys.maxsize):
        raise ValueError("Expected a non-negative integer view count")
    if study or row["url"] != "":
        from reference_import import social_post
        if social_post(row["url"])["url"] != row["url"]:
            raise ValueError("Expected a canonical social post URL")
    duration = row["duration"]
    if duration is not None and (not _seconds(duration) or duration <= 0):
        raise ValueError("Expected a positive duration in seconds")
    if "moments" in row:
        row["moments"] = _moments(row["moments"], duration)
    if row["file"] is None:
        if (not study or row["rights"] != "study" or row["permission"]
                or "sourceHash" in row or "sourceAudio" in row
                or any(row[key] is not None for key in ("sha256", "bytes", "width", "height"))):
            raise ValueError("Only a study reference can omit its file and media properties")
        return row
    if row["file"] != row["id"] + ".mp4" or duration is None:
        raise ValueError("Expected a matching footage filename and duration")
    if (not row["creator"] or row["rights"] not in ("owned", "authorized")
            or (row["rights"] == "authorized" and not row["permission"])):
        raise ValueError("Provide the creator, footage rights and any required permission")
    # This describes the source declaration. The library copy must always be silent.
    audio = row.get("sourceAudio", "silent")
    if (audio not in ("silent", "creator-original")
            or audio == "creator-original" and (study or row["rights"] != "owned")):
        raise ValueError("Only a creator's own video can declare creator-original source audio")
    for key in ("bytes", "width", "height"):
        if type(row[key]) is not int or not 0 < row[key] <= sys.maxsize:
            raise ValueError(f"Expected a positive integer for {key}")
    for key in ("sha256", "sourceHash"):
        if key in row and (not isinstance(row[key], str) or not re.fullmatch("[0-9a-f]{64}", row[key])):
            raise ValueError(f"Invalid footage {key}")
    return row


def checked_directory(path, *, create=False):
    """Reject symlinks at every level, including the target if it already exists."""
    path = Path(path).expanduser().absolute()
    if ".." in path.parts:
        raise ValueError("Use a directory without parent traversal")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            if not create:
                break
            current.mkdir(mode=0o700, exist_ok=True)
            mode = current.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        # Standard macOS aliases used by temporary files.
        if (sys.platform == "darwin" and str(current) in ("/tmp", "/var", "/etc")
                and stat.S_ISLNK(mode) and os.readlink(current) in ("private/" + part, "/private/" + part)):
            continue
        raise ValueError("Use a local directory without symbolic links")
    return path


def directory(root, kind, *, create=False):
    if not isinstance(kind, str) or kind not in FOLDERS:
        raise ValueError("Choose video or reference")
    return checked_directory(Path(root) / FOLDERS[kind], create=create)


@contextmanager
def _open(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular local footage file")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Linked footage files are unsupported")
        yield stream, info
        after = path.lstat()
        if not os.path.samestat(info, after) or info.st_ctime_ns != after.st_ctime_ns:
            raise ValueError("Footage file changed during reading")


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate footage metadata keys")
    return data


def read_metadata(path):
    """Bounded local JSON reader shared by import records and editorial annotations."""
    checked_directory(path.parent)
    with _open(path) as (stream, _):
        raw = stream.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError("Footage metadata exceeds 1 MiB")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    except (ValueError, RecursionError, OverflowError) as error:
        raise ValueError("Invalid footage JSON") from error


def load_record(path):
    """Read bounded UTF-8 metadata without accessing the referenced media."""
    path = Path(path).expanduser().absolute()
    if (path.parent.name not in FOLDERS.values() or not path.name.endswith(".info.json")
            or not ID.fullmatch(path.name.removesuffix(".info.json"))):
        raise ValueError("Expected a footage sidecar in its library directory")
    data = read_metadata(path)
    row = validate(data)
    if path.name != row["id"] + ".info.json" or path.parent.name != FOLDERS[row["kind"]]:
        raise ValueError("Footage filename or library directory does not match the record")
    return row


def fingerprint(path, *, target=None, expected_size=None):
    """Hash a local file, optionally copying the same chunks to a caller's staging stream."""
    path = Path(path).expanduser().absolute()
    checked_directory(path.parent)
    digest = hashlib.sha256()
    with _open(path) as (stream, info):
        remaining = info.st_size
        if expected_size is not None and remaining != expected_size:
            raise ValueError("Footage size mismatch")
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("Incomplete footage file")
            if target is not None and target.write(chunk) != len(chunk):
                raise ValueError("Incomplete footage copy")
            digest.update(chunk)
            remaining -= len(chunk)
        if stream.read(1):
            raise ValueError("Footage grew during hashing")
    return digest.hexdigest(), info.st_size


def verified_file(path, record):
    """Verify the current sidecar and its adjacent MP4 before using the media."""
    row = validate(record)
    if not row["file"] or row != load_record(path):
        raise ValueError("Missing or changed footage record")
    media = Path(path).expanduser().absolute().with_name(row["file"])
    if fingerprint(media, expected_size=row["bytes"])[0] != row["sha256"]:
        raise ValueError("Footage hash mismatch")
    return media
