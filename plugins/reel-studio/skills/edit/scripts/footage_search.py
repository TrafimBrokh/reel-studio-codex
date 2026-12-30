"""Find catalogued footage offline and export verified, reusable video."""
import json
import os
from pathlib import Path
import tempfile
import unicodedata

import footage_records as records
import footage_video


def fold(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def add_commands(modes):
    find = modes.add_parser("find", allow_abbrev=False,
                            help="Search local footage and reference metadata offline")
    find.add_argument("query", nargs="?", default="", help="Match all words, ignoring case")
    find.add_argument("--kind", choices=("video", "reference"), default="video",
                      help="Search videos by default. References are for study only.")
    find.add_argument("--category", type=fold, choices=records.CATEGORIES)
    find.add_argument("--tag", action="append", type=fold, default=[],
                      help="Require a tag (repeat for all)")
    find.add_argument("--limit", type=int, default=10, help="Newest date first, then descending ID (default 10)")
    annotate = modes.add_parser("annotate", allow_abbrev=False,
                                help="Index reviewed actions without changing the original record")
    annotate.add_argument("id", help="Full video ID from find")
    annotate.add_argument("--category", type=fold, choices=[c for c in records.CATEGORIES if c != "study"])
    annotate.add_argument("--tag", action="append", default=[])
    annotate.add_argument("--moment", nargs=3, action="append", required=True,
                          metavar=("START", "END", "ACTION"), help="Reviewed interval in seconds, repeatable")
    reuse = modes.add_parser("reuse", allow_abbrev=False,
                             help="Verify and copy an authorised video to a new file")
    reuse.add_argument("id", help="Full video ID from find")
    reuse.add_argument("--out", type=Path, required=True, help="Fresh .mp4 path")


def matched_moments(row, words):
    """Return None for a miss, or a list of intervals (possibly a whole-clip hit)."""
    if not words:
        return []
    fields = [row[k] for k in ("id", "subject", "title", "creator", "category", "note", "url")]
    text = fold(" ".join(fields + row["tags"]))
    labels = fold(" ".join(row.get("labels", [])))
    moments = [(m, fold(m["label"])) for m in row.get("moments", [])]
    # The clip label list includes terms collected across separate scenes.
    # If a term appears in a scene, require it in the same interval as its peers.
    required = set()
    for word in words:
        if word in text:
            continue
        if any(word in label for _, label in moments):
            required.add(word)
        elif word not in labels:
            return None
    if required:
        return [m for m, label in moments if all(w in label for w in required)] or None
    return [m for m, label in moments if any(w in label for w in words)]


def find(root, args):
    if args.limit < 1:
        raise ValueError("Use a positive --limit")
    tags = set(args.tag)
    if "" in tags:
        raise ValueError("Use a nonempty --tag")
    words = set(fold(args.query).split())
    folder = records.directory(root, args.kind)
    hits = []
    # IDs start with YYYYMMDD. Ignore unrelated sidecars from other tools.
    for path in sorted(folder.glob("*.info.json"), reverse=True):
        if not records.ID.fullmatch(path.name[:-len(".info.json")]):
            continue
        row = records.load_record(path)
        review = path.with_name(row["id"] + ".review.json")
        if row["kind"] == "video" and os.path.lexists(review):
            note = records.read_metadata(review)
            row = reviewed(row, note)
            row["reviewedMoments"] = note["moments"]
            row["review"] = str(review)
        if args.category and row["category"] != args.category:
            continue
        if not tags.issubset(map(fold, row["tags"])):
            continue
        moments = matched_moments(row, words)
        if moments is None:
            continue
        hits.append(dict(row, metadata=str(path), matchedMoments=moments))
        if len(hits) == args.limit:
            break
    return hits


def video_record(root, key):
    if not records.ID.fullmatch(key):
        raise ValueError("Use a complete video ID from find")
    path = records.directory(root, "video") / (key + ".info.json")
    if not path.is_file():
        raise ValueError("Unknown video ID. References are for study only.")
    row = records.load_record(path)
    if row["kind"] != "video" or row["rights"] not in ("owned", "authorized"):
        raise ValueError("Only authorised library videos can be reused")
    return path, row


def reviewed(row, note):
    """Only descriptive fields may change in a search result. Never modify rights."""
    if (not isinstance(note, dict) or set(note) != {"id", "sha256", "category", "tags", "moments"}
            or note["id"] != row["id"] or note["sha256"] != row["sha256"]
            or not isinstance(note["tags"], list) or not isinstance(note["moments"], list)
            or not note["moments"]):
        raise ValueError("Invalid review or video changed since review")
    return records.validate(dict(row, category=note["category"], tags=row["tags"] + note["tags"],
                                 moments=note["moments"] + row.get("moments", [])))


def annotate(root, args):
    path, row = video_record(root, args.id)
    review = path.with_name(row["id"] + ".review.json")
    if os.path.lexists(review):
        raise ValueError("This video already has a review")
    moments = [dict(start=float(start), end=float(end), label=label)
               for start, end, label in args.moment]
    note = dict(id=args.id, sha256=row["sha256"], category=args.category or row["category"],
                tags=args.tag, moments=moments)
    reviewed(row, note)
    records.verified_file(path, row)
    with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
        temp.write((json.dumps(note, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())
        temp.flush()
        os.link(temp.name, review)
    return dict(id=args.id, review=str(review), moments=len(moments))


def reuse(root, args):
    path, row = video_record(root, args.id)
    out = args.out.expanduser()
    if out.suffix.lower() != ".mp4":
        raise ValueError("Choose a fresh .mp4 output")
    out = records.checked_directory(out.parent, create=True) / out.name
    if out.is_symlink() or out.exists():
        raise ValueError("Choose a fresh .mp4 output")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        staged = Path(tmp) / "clip.mp4"
        with staged.open("xb") as pending:
            signature = records.fingerprint(path.parent / row["file"], target=pending,
                                            expected_size=row["bytes"])
        if signature != (row["sha256"], row["bytes"]):
            raise ValueError("Library video checksum mismatch")
        info = footage_video.inspect_video(staged)
        if info["codec"] != "h264" or any(info[k] != row[k] for k in ("width", "height", "duration")):
            raise ValueError("Expected the recorded silent H.264 video")
        if records.load_record(path) != row:
            raise ValueError("Footage metadata changed during export")
        staged.chmod(0o600)
        os.link(staged, out)  # Atomic no-replace, even if another writer raced us.
    provenance = {k: row[k] for k in ("id", "sha256", "bytes", "rights", "creator", "permission", "url")}
    return dict(provenance, file=str(out), metadata=str(path))


def dispatch(root: Path, args):
    if args.command == "find":
        return find(root, args)
    if args.command == "annotate":
        return annotate(root, args)
    if args.command == "reuse":
        return reuse(root, args)
    raise ValueError("Unknown footage command")
