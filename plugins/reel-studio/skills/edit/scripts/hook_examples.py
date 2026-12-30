"""Look up original bilingual opening lines and what a real shoot would need to show."""
import argparse
import re

from hook_library import common_args, contains, load_cards, read_rows, report, search_text, valid_text
from screenplay_timing import timings


def load_examples(cards):
    rows = read_rows("hook_examples.json")
    seen = {key: set() for key in ("id", "en", "ru", "proof")}
    for i, row in enumerate(rows, 1):
        if (set(row) != {*seen, "archetype"} or not all(map(valid_text, row.values()))
                or row["archetype"] not in cards
                or not re.fullmatch(re.escape(row["archetype"]) + r"-[0-9]{2,}", row["id"])):
            raise ValueError(f"Invalid example or archetype at position {i}.")
        for key in seen:
            value = row[key].casefold().strip()
            if value in seen[key]:
                raise ValueError(f"Repeated {key} at position {i}.")
            seen[key].add(value)
        for language in ("en", "ru"):
            timings([row[language], "body", "close"], 20, 150)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    common_args(parser)
    parser.add_argument("--archetype", help="Exact ID from hook_library.py")
    parser.add_argument("--id", help="Exact example ID, such as visible-delta-01")
    parser.add_argument("--language", choices=("en", "ru"), help="Keep one spoken language after search")
    parser.add_argument("--max-seconds", type=float, help="Limit each shown read to 1–4 estimated seconds at 150 WPM")
    args = parser.parse_args()
    try:
        cards = load_cards()
        if args.archetype is not None and args.archetype not in cards:
            raise ValueError("Unknown archetype. Browse hook_library.py for IDs.")
        rows = load_examples(cards)
        if args.id is not None and not any(row["id"] == args.id for row in rows):
            raise ValueError("Unknown opening example ID.")
        query = search_text(args.query)
        matches = [row for row in rows if (not args.id or row["id"] == args.id)
                   and (not args.archetype or row["archetype"] == args.archetype) and contains(row, query)]
        if args.language:
            for row in matches:
                del row["ru" if args.language == "en" else "en"]
        if args.max_seconds is not None:
            if not 1 <= args.max_seconds <= 4:
                raise ValueError("--max-seconds must be between 1 and 4.")
            matches = [row for row in matches if all(
                timings([row[lang], "body", "close"], 20, 150)[0][1] <= args.max_seconds
                for lang in ("en", "ru") if lang in row)]
        report(matches, args)
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
