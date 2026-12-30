"""Review selected spoken lines against literal phrases in a local brand brief."""
import argparse
from html import unescape
import json
import os
from pathlib import Path
import re
import stat
from unicodedata import normalize

from content_plan import read_text
from screenplay import line, unique_object


def local_text(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Supply a local regular file.")
        return read_text(stream)


def markdown(text):
    """Separate prose with original line numbers from fenced examples and rules."""
    prose, blocks = [], []
    fence = block = None
    for number, raw in enumerate(text.splitlines(), 1):
        if fence:
            if raw.strip().startswith(fence) and not raw.strip().strip(fence[0]):
                fence = block = None
            elif block is not None:
                block.append(raw)
            continue
        match = re.match(r"^ {0,3}(`{3,}|~{3,})", raw)
        if match:
            fence = match[1]
            if raw == "```reel-brand":
                block = []
                blocks.append(block)
        elif raw.strip():
            prose.append((number, raw.strip()))
    if fence:
        raise ValueError("Close the Markdown code fence.")
    return prose, blocks


def folded(value):
    return normalize("NFC", value.casefold())


def brand_rules(text):
    _, blocks = markdown(text)
    if len(blocks) != 1:
        raise ValueError("Include exactly one fenced JSON block starting with ```reel-brand.")
    rules = json.loads("\n".join(blocks[0]), object_pairs_hook=unique_object)
    if not isinstance(rules, dict) or set(rules) != {"channel", "voice", "avoid", "review", "cta"}:
        raise ValueError("Expected a reel-brand object with channel, voice, avoid, review and cta.")
    for key in ("channel", "voice"):
        rules[key] = line(rules[key], key, 1024)
    for key in ("avoid", "review", "cta"):
        phrases = rules[key]
        if not isinstance(phrases, list) or not 1 <= len(phrases) <= 128:
            raise ValueError(f"{key} needs 1–128 literal phrases.")
        rules[key] = [line(phrase, key, 500) for phrase in phrases]
        if len(set(map(folded, rules[key]))) != len(phrases):
            raise ValueError(f"Remove duplicate phrases in {key}.")
    return rules


def spoken_lines(path):
    text = local_text(path)
    suffix = path.suffix.lower()
    if suffix == ".json":
        script = json.loads(text, object_pairs_hook=unique_object)
        shots = script.get("shots") if isinstance(script, dict) else None
        if not isinstance(shots, list) or not all(isinstance(s, dict) for s in shots):
            raise ValueError("Supply script.json with selected shots and spoken lines.")
        rows = [(i, s.get("spoken")) for i, s in enumerate(shots, 1)]
        source = "shot"
    elif suffix == ".txt":
        rows = [(i, s.strip()) for i, s in enumerate(text.splitlines(), 1) if s.strip()]
        source = "line"
    elif suffix == ".md":
        prose, _ = markdown(text)
        # Only the selected take is blockquoted in a screenplay.py shoot sheet.
        quotes = [(i, s[1:].strip()) for i, s in prose if s.startswith(">")]
        if not quotes and any(s.startswith(("- [ ]", "- Say ·", "- Речь ·")) for _, s in prose):
            raise ValueError("Mark spoken lines with > or supply spoken.txt.")
        rows = [(i, unescape(re.sub(r"\\([\\`*_\[\]#!|~])", r"\1", s)))
                for i, s in (quotes or prose) if quotes or not re.match(r"^#{1,6}\s", s)]
        source = "line"
    else:
        raise ValueError("Choose spoken text (.txt or .md) or screenplay output (.json).")
    if not 1 <= len(rows) <= 40:
        raise ValueError("Expected 1–40 spoken lines.")
    return source, [(i, folded(line(s, f"Spoken {source} {i}", 500))) for i, s in rows]


def review(rules, source, rows):
    def literal(phrase):
        value = folded(phrase)
        # A punctuation rule such as a dash can apply between adjacent words.
        left = r"(?<!\w)" if re.match(r"\w", value[0]) else ""
        right = r"(?!\w)" if re.match(r"\w", value[-1]) else ""
        return re.compile(left + re.escape(value) + right)

    def hits(key):
        patterns = [(phrase, literal(phrase)) for phrase in rules[key]]
        return [{"line": i, "phrase": phrase} for i, text in rows
                for phrase, pattern in patterns if pattern.search(text)]

    avoid, verify, cta = hits("avoid"), hits("review"), hits("cta")
    last = rows[-1][0]
    matched = any(hit["line"] == last for hit in cta)
    return {
        "channel": rules["channel"], "voice": rules["voice"],
        "line_source": source, "lines_checked": len(rows),
        "avoid": avoid, "review": verify,
        "cta": {"closing_line": last, "matched_close": matched,
                "matches": cta, "expected": rules["cta"]},
        "needs_review": bool(avoid or verify or not matched),
        "limitations": "Literal phrases within each spoken line only. Check context, paraphrases, "
                       "claims, voice and the final call to action by hand."
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--brand", type=Path, required=True, help="Local brand.md with a reel-brand JSON block")
    parser.add_argument("--script", type=Path, required=True, help="spoken.txt, script.md or script.json")
    parser.add_argument("--out", type=Path, help="Also write a new private JSON report")
    parser.add_argument("--strict", action="store_true",
                        help="Exit 1 after reporting avoid/review hits or a missing closing CTA match")
    args = parser.parse_args()
    try:
        rules = brand_rules(local_text(args.brand))
        report = review(rules, *spoken_lines(args.script))
        output = json.dumps(report, ensure_ascii=False, indent=2)
        if args.out:
            with open(args.out, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
                stream.write(output + "\n")
        print(output)
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))
    return int(args.strict and report["needs_review"])


if __name__ == "__main__":
    raise SystemExit(main())
