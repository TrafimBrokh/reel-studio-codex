"""Find filmable opening ideas and their proof requirements in the bundled library."""
import argparse
import json
import os
from pathlib import Path
import re

from screenplay_timing import timings

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FORMATS = ("tutorial", "demo", "story", "review", "interview", "explainer")
FIELDS = ("id", "name", "motive", "emotion", "opening", "camera", "proof", "payoff", "avoid", "example")


def read_rows(filename):
    def unique_keys(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError(f"Duplicate JSON key in {filename}.")
        return obj

    rows = json.loads((ASSETS / filename).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Expected a list of cards in {filename}.")
    return rows


def valid_text(value):
    return isinstance(value, str) and value.isprintable() and 1 <= len(value.strip()) <= 500


def load_cards():
    cards = {}
    for number, row in enumerate(read_rows("hook_archetypes.json"), 1):
        formats, beats = row.get("formats"), row.get("beats")
        if (set(row) != {*FIELDS, "formats", "beats"} or not all(valid_text(row[k]) for k in FIELDS)
                or not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+", row["id"])
                or row["id"] in cards or not isinstance(formats, list) or not formats
                or any(f not in FORMATS for f in formats) or len(set(formats)) != len(formats)
                or not isinstance(beats, list) or not 3 <= len(beats) <= 5 or not all(map(valid_text, beats))):
            raise ValueError(f"Invalid or duplicate hook card at position {number}.")
        timings([row["example"], "body", "close"], 20, 150)
        cards[row["id"]] = row
    return cards


def common_args(parser):
    parser.add_argument("--query", help="Case-insensitive substring in any field")
    parser.add_argument("--limit", type=int, help="Positive number of results after filtering")
    parser.add_argument("--out", type=Path, help="Also write a new private JSON file")


def search_text(text):
    if text is None:
        return ""
    if not valid_text(text):
        raise ValueError("Use 1–500 printable characters on one line.")
    return text.casefold().strip()


def contains(row, query):
    # Let a brief like "Meta Ads" match the same IDs as "meta-ads".
    if query in row["id"].casefold().replace("-", " "):
        return True
    return any(query in value.casefold() for field in row.values()
               for value in (field if isinstance(field, list) else [field]))


def report(rows, args):
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit must be positive.")
    data = {"total": len(rows), "matches": rows[:args.limit]}
    output = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
            stream.write(output + "\n")
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    common_args(parser)
    parser.add_argument("--format", choices=FORMATS)
    parser.add_argument("--emotion", help="Substring of the intended emotional change")
    parser.add_argument("--id", help="One exact archetype ID")
    parser.add_argument("--topic", help="Add a worksheet for this topic to each result")
    args = parser.parse_args()
    try:
        cards = load_cards()
        if args.id is not None and args.id not in cards:
            raise ValueError("Unknown ID. Omit --id to browse all archetypes.")
        query, emotion = search_text(args.query), search_text(args.emotion)
        rows = [c for c in cards.values()
                if (not args.id or c["id"] == args.id) and (not args.format or args.format in c["formats"])
                and emotion in c["emotion"].casefold() and contains(c, query)]
        if args.topic is not None:
            if not valid_text(args.topic):
                raise ValueError("Use a topic of 1–500 printable characters on one line.")
            # Keep the topic separate from the instructions. Never fabricate a claim or fact index.
            for row in rows:
                row["brief"] = {
                    "topic": args.topic,
                    "hook": {"angle": row["name"], "archetype": row["id"], "emotion": row["emotion"]},
                    "write": ["spoken", "super", "visual", "proof_beat", "reason"],
                    "evidence_needed": row["proof"],
                }
        report(rows, args)
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
