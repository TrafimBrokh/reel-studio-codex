"""Export an explicitly chosen cover and its private decision record. Never post."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import shutil

from PIL import Image

from cover_design import checked_text
import cover_reference
from covers import SIZE, STYLES
from project import number


def _read(path, limit):
    if path.parent.is_symlink():
        raise ValueError("Choose the original cover directory")
    return cover_reference.read_local(path, limit)


def _document(raw):
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=cover_reference.unique_keys)
    except RecursionError:
        raise ValueError("Cover JSON too deeply nested") from None
    if not isinstance(data, dict):
        raise ValueError("Expected a cover JSON object")
    return data


def _image(path):
    raw = _read(path, 16 * 1024**2)
    # Export the exact rendered bytes, without carrying arbitrary metadata,
    # extra animation frames or hidden attachments into the publication kit.
    if raw[8:16] != b"\0\0\0\rIHDR":
        raise ValueError("Expected a cover PNG")
    offset = 8 + 12 + 13  # signature, chunk header + CRC, fixed IHDR data
    while raw[offset+4:offset+8] == b"IDAT":
        offset += 12 + int.from_bytes(raw[offset:offset+4], "big")
    if len(raw) != offset + 12 or raw[offset:] != b"\0\0\0\0IEND\xaeB`\x82":
        raise ValueError("Use the original complete rendered PNG without metadata")
    try:
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if image.size != SIZE or image.mode != "RGB":
                raise ValueError("Use a 1080 x 1920 RGB cover")
            image.verify()
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            image.load()
    except (SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("Damaged cover PNG") from error
    return raw


def _validate(decision, image):
    required = {"coverDecisionVersion", "file", "sha256", "style", "at", "position",
                "tilt", "accent", "series", "title", "text", "reason", "provenance"}
    if (set(decision) - {"font"} != required or type(decision["coverDecisionVersion"]) is not int
            or decision["coverDecisionVersion"] != 1 or decision["file"] != "cover.png"):
        raise ValueError("Expected a v1 cover decision for cover.png")
    if decision["sha256"] != sha256(image).hexdigest():
        raise ValueError("The chosen PNG has changed. Review the cover again")
    cover_reference.normalize_reference({k: decision[k] for k in cover_reference.FIELDS if k in decision})
    number(decision["at"], 0, 1800, "source time")
    if decision["style"] != "minimal" and decision["tilt"] != 0:
        raise ValueError("Only a minimal sticker may be tilted")
    for key, limit in (("title", 72), ("text", 216)):
        if decision[key] != "":
            checked_text(decision[key], limit, key, multiline=True)
    if decision["reason"] is not None:
        checked_text(decision["reason"], 500, "reason")
    origin = decision["provenance"]
    if (not isinstance(origin, dict) or set(origin) != {"reportSha256", "sourceSha256", "imageHashChecked"}
            or type(origin["imageHashChecked"]) is not bool):
        raise ValueError("Expected cover provenance")
    for key in ("reportSha256", "sourceSha256"):
        digest = origin[key]
        if key == "sourceSha256" and digest is None:
            continue
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid provenance digest")


def selection_files(directory):
    """Validate once and return the exact bytes that are safe to copy into a kit."""
    folder = Path(directory).expanduser()
    raw = _read(folder/"decision.json", 32 * 1024)
    decision = _document(raw)
    image = _image(folder/"cover.png")
    _validate(decision, image)
    return decision, {"cover.png": image, "decision.json": raw}


def verify_selection(directory):
    """Check a local selection without implying editorial or publication approval."""
    return selection_files(directory)[0]


def select(report_path, style, out, reason=None):
    report_path = Path(report_path).expanduser()
    if report_path.suffix.lower() != ".json":
        raise ValueError("Choose a covers.json report")
    raw = _read(report_path, 4 * 1024**2)
    report = _document(raw)
    rows = report.get("variants")
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(STYLES):
        raise ValueError("Expected one to three cover variants")
    variants = {}
    for row in rows:
        key = row.get("style") if isinstance(row, dict) else None
        if key not in STYLES or key in variants or row.get("file") != f"cover-{key}.png":
            raise ValueError("Expected unique cover styles with matching PNG filenames")
        variants[key] = row
    if style not in variants:
        raise ValueError("Requested style is missing from this cover set")
    chosen = variants[style]
    if "sourceSha256" in report and "sha256" not in chosen:
        raise ValueError("Missing cover checksum. Render the cover set again")
    source, source_hash = {}, None
    if "source" in report or "sourceSha256" in report:
        if report.get("source") != "source.json":
            raise ValueError("Expected source.json beside the cover report")
        data = _read(report_path.parent/"source.json", 4 * 1024**2)
        source_hash = sha256(data).hexdigest()
        if report.get("sourceSha256", source_hash) != source_hash:
            raise ValueError("The source changed. Render the edited design before selection")
        source = _document(data)
        if type(source.get("coverVersion")) is not int or source["coverVersion"] != 1:
            raise ValueError("Expected a v1 cover source")
    image = _image(report_path.parent/chosen["file"])
    digest = sha256(image).hexdigest()
    if chosen.get("sha256", digest) != digest:
        raise ValueError("The rendered PNG changed. Review a fresh render before selection")
    # Earlier reports recorded only style and time. Use their saved design
    # settings where available and mark the absence of a render checksum.
    minimal = style == "minimal"
    title = chosen.get("title", source.get("title", ""))
    series = chosen.get("series", source.get("series", ""))
    text = (series or title) if minimal else title
    if style == "bold" and isinstance(text, str):
        text = text.upper()
    decision = dict(coverDecisionVersion=1, style=style, file="cover.png", sha256=digest,
                    at=chosen.get("at"), title=title, series=series, text=chosen.get("text", text),
                    position=chosen.get("position", "auto"), tilt=chosen.get("tilt", 6 if minimal else 0),
                    accent=chosen.get("accent", source.get("accent", "#FBD85C")), reason=reason,
                    provenance=dict(reportSha256=sha256(raw).hexdigest(), sourceSha256=source_hash,
                                    imageHashChecked="sha256" in chosen))
    if chosen.get("font") is not None:
        decision["font"] = chosen["font"]
    _validate(decision, image)
    record = json.dumps(decision, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    folder = Path(out).expanduser().absolute()
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        for name, payload in (("cover.png", image), ("decision.json", record.encode("utf-8"))):
            with (folder/name).open("xb") as target:
                target.write(payload)
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder/"decision.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("report", type=Path, help="Local covers.json from covers.py")
    parser.add_argument("--style", required=True, choices=STYLES, help="Reviewed design")
    parser.add_argument("--reason", help="Private note, up to 500 printable characters")
    parser.add_argument("--out", "-o", required=True, type=Path, help="Fresh selection directory")
    args = parser.parse_args()
    try:
        print(select(args.report, args.style, args.out, args.reason))
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
