"""Verify and copy local drafts for a reel package. No remote publishing operations."""
import json
from pathlib import Path
import re
import shutil

from cover_select import selection_files
from publish_calendar import calendar_text, listing_text, publication_review, slots
from publish_kit import (PLATFORMS, campaign, checked, document, fields, markdown,
                         opening_match, rows, validate_caption)


def _copy(out, files):
    out = Path(out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        for name, body in files.items():
            with (out / name).open("xb") as stream:
                stream.write(body)
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise


def copy_selection(directory, out):
    """Export the reviewed image and its decision only, excluding raw frames and references."""
    decision, files = selection_files(directory)
    _copy(out, files)
    return decision


def _read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular {path.name} in the draft folder")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Unexpected size for {path.name}")
    return raw


def _post(post, ident, platform, timed):
    fields(post, {"id", "file", "platform", "title", "description", "caption", "slot", "primary_in_opening",
                  "custom_description", "keywords", "hashtags", "phase", "market", "cta_keyword", "tag_count",
                  "geotag", "audience", "goal"})
    if (post["id"], post["file"], post["platform"]) != (ident, ident + ".txt", platform):
        raise ValueError(f"Expected the draft for {ident}")
    campaign(post["phase"], post["market"], post["cta_keyword"], post["geotag"], post["tag_count"])
    for key in ("audience", "goal"):
        if key in post:
            checked(post[key], 160, key)
    if platform != "instagram" and post["geotag"] is not None:
        raise ValueError("Only Instagram drafts can have an approved location")
    checked(post["title"], 100, "title")
    desc = checked(post["description"], 5000, "description", True)
    keywords = post["keywords"]
    if not isinstance(keywords, list) or len(keywords) > 10:
        raise ValueError(f"Invalid search terms for {ident}")
    for keyword in keywords:
        checked(keyword, 80, "keyword")
    if (type(post["custom_description"]) is not bool
            or post["primary_in_opening"] is not opening_match(platform, post["title"], desc, keywords)):
        raise ValueError(f"Invalid copy flags for {ident}")
    tags = post["hashtags"]
    if (not isinstance(tags, list) or len(tags) > post["tag_count"]
            or not all(isinstance(t, str) and re.fullmatch(r"#\w{1,40}", t) for t in tags)
            or len({t.casefold() for t in tags}) != len(tags)):
        raise ValueError(f"Invalid tags in {ident}")
    caption = desc + ("\n\n" + " ".join(tags) if tags else "")
    if caption != post["caption"] or re.search(r"[#＃]\w", desc + " " + post["title"]):
        raise ValueError(f"Inconsistent caption for {ident}")
    validate_caption(platform, post["title"], caption)
    slot = post["slot"]
    if timed:
        if slot != slots(slot["local"][:16], slot["timezone"], 1, 1)[0]:
            raise ValueError(f"Inconsistent calendar slot for {ident}")
    elif slot is not None:
        raise ValueError("Expected either all or no calendar slots")
    return caption.encode()


def _kit(directory):
    folder = Path(directory)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Choose a local publication draft folder")
    kit = document(folder / "kit.json", 4_000_000)
    fields(kit, {"status", "published", "language", "source", "edit", "posts", "review", "cover"})
    if (kit["status"] != "draft" or kit["published"] is not False or kit["language"] not in ("en", "ru")
            or kit["source"] not in ("captions", "script", "plan")):
        raise ValueError("Expected unpublished Reel Studio drafts")
    edit = kit["edit"]
    if edit is not None:
        fields(edit, {"seconds", "caption_count", "matches_script"})
        if (type(edit["seconds"]) not in (int, float) or type(edit["caption_count"]) is not int
                or type(edit.get("matches_script", False)) is not bool):
            raise ValueError("Invalid timeline summary")
    posts = rows(kit["posts"], "posts", 31 * len(PLATFORMS))
    if len(posts) % len(PLATFORMS):
        raise ValueError("Incomplete publication draft set")
    files = {}
    if "cover" in kit:
        decision, files = selection_files(folder)
        if kit["cover"] != decision or len(posts) != len(PLATFORMS):
            raise ValueError("Cover decision does not match this draft set")
    timed = posts[0]["slot"] is not None
    expected = {}
    for index, post in enumerate(posts):
        source, offset = divmod(index, len(PLATFORMS))
        platform = tuple(PLATFORMS)[offset]
        ident = f"{source + 1:02d}-{platform}"
        expected[ident + ".txt"] = _post(post, ident, platform, timed)
        if offset and post["slot"] != posts[index - offset]["slot"]:
            raise ValueError(f"Inconsistent timing for {ident}")
    if (type(kit["review"]["ready_for_review"]) is not bool
            or kit["review"] != publication_review(posts, kit["review"]["launch_date"])):
        raise ValueError("Stale launch checks. Regenerate the publication drafts")
    expected["kit.md"] = markdown(kit).encode()
    expected["publications.md"] = listing_text(kit).encode()
    if timed:
        calendar = _read(folder / "calendar.ics", 512_000).decode()
        match = re.search(r"\r\nDTSTAMP:([0-9]{8}T[0-9]{6}Z)\r\n", calendar)
        if not match or calendar != calendar_text(posts, kit["language"], stamp=match[1]):
            raise ValueError("Calendar does not match these draft slots")
        files["calendar.ics"] = calendar.encode()
    for name, body in expected.items():
        if _read(folder / name, len(body)) != body:
            raise ValueError(f"Stale {name}. Regenerate the publication drafts")
    files.update(expected)
    files["kit.json"] = (json.dumps(kit, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    return kit, files


def _validated(directory):
    try:
        return _kit(directory)
    except (KeyError, AttributeError, IndexError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Malformed publication kit. Regenerate it with publish_kit.py") from exc


def verify_kit(directory):
    """Check local consistency, including review flags. Flags may still need editorial action."""
    return _validated(directory)[0]


def copy_kit(directory, out):
    """Rebuild the known draft files only. Reject edited Markdown, captions and reminders."""
    kit, files = _validated(directory)
    _copy(out, files)
    return kit
