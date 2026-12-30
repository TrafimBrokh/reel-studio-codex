"""Compare above-median posts with same-account examples and plan original shoots."""
import argparse
import csv
import datetime
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import ig_scrape
import rank_outliers
from competitor_evidence import account_table, quote, write_evidence
from competitor_frames import frames, timeline
from competitor_patterns import analyze
from competitor_rank import breakdown, pairs
from competitor_slides import slides
from competitor_speech import full_speech, opening
from plan_niche import prompts


def save(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def collect(args):
    """Preview offline, or reserve the run before submitting one explicitly capped request."""
    if not (1 <= args.days <= 365 and 1 <= args.limit <= 200):
        raise ValueError("Use 1–365 days and a limit of 1–200.")
    handles = ig_scrape.read_handles(args.handles_file) if args.handles_file else ig_scrape.usernames(args.handles)
    payload = dict(username=handles, resultsLimit=args.limit, skipPinnedPosts=True,
                   onlyPostsNewerThan=f"{args.days} days")
    if args.image_links:
        print("Includes eligible static image links in the private dataset. No media downloaded.")
    if not args.execute:
        print("Preview only. No request sent.")
        print(json.dumps(payload, indent=2))
        return None, {}
    if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,4})?", args.max_usd or "") or float(args.max_usd) <= 0:
        raise ValueError("--execute requires a positive user-approved --max-usd amount.")
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        raise ValueError("Set APIFY_TOKEN in the environment.")
    args.out.mkdir(mode=0o700, parents=True)
    save(args.out / "request.json", dict(payload, maxTotalChargeUsd=args.max_usd, imageLinks=args.image_links))
    rows = ig_scrape.run_once(token, payload, args.max_usd, image_links=args.image_links)
    save(args.out / "dataset.json", rows)
    counts = Counter(str(row.get("ownerUsername")).lower() for row in rows)
    return rows, {h: counts[h] for h in handles}


def manifest(path, total):
    """An explicit sidecar is the sole source of media paths."""
    if not path:
        return {}
    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError("Use a local JSON manifest up to 1 MiB.")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("--media must map row numbers to local files.")
    extensions = {"clip": {".mov", ".mp4", ".mkv", ".webm"}, "transcript": {".srt", ".json"},
                  "slides": {".jpg", ".jpeg", ".png", ".webp"}}
    base = path.resolve().parent
    for row, entry in data.items():
        if not re.fullmatch("[1-9][0-9]{0,5}", row) or int(row) > total:
            raise ValueError("Invalid media row. Use 1-based data rows, excluding the CSV header.")
        if not isinstance(entry, dict) or not entry or set(entry) - extensions.keys():
            raise ValueError(f"Media row {row} requires clip, transcript or slides.")
        for key, value in entry.items():
            names = value if key == "slides" else [value]
            if not isinstance(names, list) or not 1 <= len(names) <= 20:
                raise ValueError(f"Use an ordered list of 1–20 local images for row {row}.")
            items = []
            for name in names:
                if (not isinstance(name, str) or Path(name).is_absolute() or ":" in name
                        or not name.isprintable() or ".." in Path(name).parts):
                    raise ValueError(f"Expected a relative local {key} path for row {row}.")
                item = base / name
                if (item.is_symlink() or base not in item.resolve().parents
                        or item.suffix.lower() not in extensions[key] or not item.is_file()):
                    raise ValueError(f"Invalid local {key} for row {row}. Keep files under the manifest folder.")
                items.append(item.resolve())
            entry[key] = items if key == "slides" else items[0]
    return data


def prepare(post, media, out, language, full=False):
    row = str(post["row"])
    entry = media.get(row, {})
    stem = "row-" + row
    post["url"] = rank_outliers.canonical_url(post["url"])
    post["evidence"] = f"evidence/{stem}.md"
    timestamp = post["timestamp"]
    if isinstance(timestamp, str) and re.fullmatch(r"[0-9T:Z +.\-]{8,40}", timestamp):
        try:
            datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            post["timestamp"] = None
    else:
        post["timestamp"] = None
    if post["type"] not in ("image", "reel", "carousel", "photo", "short", "video"):
        post["type"] = "unknown"
    # Keep a category only. A caption cannot establish what was said in the clip.
    caption = post.pop("caption") or ""
    post["caption_cue"] = None
    if isinstance(caption, str):
        for label, cue in (("save", "save|сохрани(?:те)?"), ("comment", "comment|напиши(?:те)?"),
                           ("share", "share|поделись|поделитесь"), ("follow", "follow|подпишись|подпишитесь")):
            if re.search(r"\b(?:" + cue + r")\b", caption, re.I):
                post["caption_cue"] = label
                break
    if full:
        post["opening"], post["transcript"] = full_speech(entry, out, stem, language)
    else:
        post["opening"] = opening(entry, out, stem, language)
        post["transcript"] = None
    post["frames"] = frames(entry["clip"], out, stem) if "clip" in entry else None
    post["timeline"] = timeline(entry["clip"], out, stem) if full and "clip" in entry else None
    post["slides"] = slides(entry["slides"], out, stem) if "slides" in entry else None


def patterns(cards):
    """Cite the first matching row per account, even for multiple winning posts."""
    observed, controls = defaultdict(dict), defaultdict(dict)
    for card in cards:
        if card["standout"]["low_confidence"]:
            continue
        for side, label, table in (("standout", "hook", observed), ("typical", "typical_hook", controls)):
            post = card[side]
            for category, value in (("hook", card[label]), ("format", post["type"]),
                                    ("caption keyword", post["caption_cue"])):
                if value and value not in ("unknown", "unclassified"):
                    table[(category, value)].setdefault(post["ownerUsername"], post["row"])
    ranked = sorted(observed.items(), key=lambda item: -len(item[1]))
    return [dict(category=k, label=v, rows=list(rows.values()), typical_rows=list(controls[(k, v)].values()))
            for (k, v), rows in ranked if len(rows) >= 2]


def brief(report):
    s = report["summary"]
    lines = [f"# {quote(report['niche'])} · {report['date']}", "", "## Repeated across accounts", ""]
    for pattern in report["patterns"]:
        sources = ", ".join(map(str, pattern["rows"]))
        controls = ", ".join(map(str, pattern["typical_rows"])) or "none observed"
        lines.append(f"- {pattern['category']} · {pattern['label']} across {len(pattern['rows'])} accounts "
                     f"(rows {sources}) · typical rows {controls}")
    if not report["patterns"]:
        lines.append("No repeat established across two qualifying accounts.")
    lines += ["", f"Rows {s['rows']} · scored {s['scored']} · pairs by {report['metric']} {s['pairs']} · "
              f"small-sample pairs excluded from repeats {s['low_confidence_pairs']}.",
              "Patterns describe the selected posts only. Missing evidence can hide repeats. Caption keywords may be incidental. "
              "Verify the timings and visual format before testing a hypothesis."]
    for key, values in (("Excluded rows", s["exclusions"]), ("Returned posts", report["coverage"])):
        if values:
            lines += ["", key + " · " + ", ".join(f"{k} ({v})" for k, v in values.items())]
    lines += ["", "[Browse the evidence by row](evidence/index.md) · One citation per account for each pattern."]
    lines += account_table(report["accounts"])
    if not report["pairs"]:
        lines += ["", "No above-median comparison. Check sample size, metric columns and positive medians."]
    for index, card in enumerate(report["pairs"], 1):
        a = card["standout"]
        flag = " · low confidence" if a["low_confidence"] else ""
        lines += ["", f"## {index}. @{a['ownerUsername']} · {a['breakout']:.4g}×{flag}", "",
                  f"Account median {a['handle_median']} from {a['handle_post_count']} posts. "
                  f"Opening category {card['hook']} · reported type {card['format']}.", ""]
        for role in ("standout", "typical"):
            p = card[role]
            source = f"row {p['row']}"
            if p["url"]:
                source = f"[{source}]({p['url']})"
            stamp = " · " + p["timestamp"] if p["timestamp"] else ""
            keyword = " · caption keyword " + p["caption_cue"] if p["caption_cue"] else ""
            lines.append(f"- {role.title()} · {source}{stamp} · {p[p['metric']]} {p['metric']} · {p['type']}{keyword}")
            lines.append(f"  - [Row evidence]({p['evidence']})")
            op = p["opening"]
            if op["text"]:
                lines.append(f"  - {op['source']} {op['start']:g}–{op['end']:g} s · {quote(op['text'])}")
            if op["note"]:
                lines.append("  - " + op["note"])
            for key, label in (("frames", "Opening frames"), ("timeline", "Timeline"), ("slides", "Slides")):
                data = p[key]
                if data:
                    lines.append(f"  - [{label}]({data['sheet']})" if data["sheet"] else "  - " + data["note"])
            if p["transcript"] and p["transcript"]["file"]:
                lines.append(f"  - [Timed transcript]({p['transcript']['file']})")
        lines += ["", card["contrast"], "", "**Hypothesis** " + card["hypothesis"]]
    if report["ideas"]:
        lines += ["", "## Original shoots to test", ""] + [f"- {quote(idea)}" for idea in report["ideas"]]
    return "\n".join(lines) + "\n"


def run(args):
    if args.language and not re.fullmatch("[a-z]{2,3}", args.language):
        raise ValueError("Use a lowercase Whisper language code, e.g. en or ru.")
    if not 1 <= args.winners_per_account <= 5:
        raise ValueError("Choose 1–5 winners per account.")
    if not 1 <= args.top <= 30 or not 2 <= args.min_posts <= 1000 or not 1 <= len(args.niche.strip()) <= 160:
        raise ValueError("Use 1–30 accounts, a confidence threshold of 2–1000 posts and a niche of 1–160 characters.")
    if args.handles or args.handles_file:
        if args.media:
            raise ValueError("Map media to dataset.json after collection using --dataset.")
        rows, coverage = collect(args)
        if rows is None:
            return
        media = {}
    else:
        if args.image_links:
            raise ValueError("--image-links applies only to Instagram collection.")
        if args.execute or args.max_usd is not None:
            raise ValueError("Billing flags apply only to Instagram collection.")
        if not args.dataset.is_file() or args.dataset.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("Use a local CSV or JSON dataset up to 8 MiB.")
        rows, coverage = rank_outliers.load_posts(args.dataset), {}
        media = manifest(args.media, len(rows))
        args.out.mkdir(mode=0o700, parents=True)
    selected, summary = pairs(rows, args.metric, args.top, args.min_posts, args.winners_per_account)
    cards, prepared = [], {}
    for pair in selected:
        # A typical post can be shared by several winners. Decode and save it once.
        for post in pair:
            if post["row"] not in prepared:
                prepare(post, media, args.out, args.language, args.full)
                prepared[post["row"]] = post
        standout, typical = (prepared[p["row"]] for p in pair)
        cards.append(dict(standout=standout, typical=typical, **analyze(standout, typical, args.niche)))
    ideas = list(dict.fromkeys(c["idea"] for c in cards))[:4]
    if len(ideas) == 1:
        prompt, _ = prompts(args.niche, "en")[3]
        ideas.append(" ".join([prompt[2].format(p=args.niche), *prompt[4:8]]))
    report = dict(date=datetime.date.today().isoformat(), niche=args.niche, metric=args.metric,
                  accounts=breakdown(rows, args.min_posts), winners_per_account=args.winners_per_account,
                  full=args.full, summary=summary, coverage=coverage, pairs=cards, patterns=patterns(cards), ideas=ideas)
    write_evidence(report, args.out)
    save(args.out / "report.json", report)
    with (args.out / "brief.md").open("x", encoding="utf-8") as file:
        file.write(brief(report))
    print(args.out / "brief.md")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--dataset", type=Path, help="Local post CSV or JSON")
    sources.add_argument("--handles", nargs="+", help="Preview a public Instagram metadata request")
    sources.add_argument("--handles-file", type=Path, help="Local list with one public Instagram username per line")
    parser.add_argument("--niche", required=True)
    parser.add_argument("--out", type=Path, required=True, help="Fresh private run directory")
    parser.add_argument("--media", type=Path, help="Trusted local JSON manifest keyed by dataset row")
    parser.add_argument("--full", action="store_true", help="Save complete timed speech and sample the whole clip")
    parser.add_argument("--image-links", action="store_true", help="Keep static CDN links from --handles privately")
    parser.add_argument("--language", help="Whisper language code, e.g. en or ru (default auto)")
    parser.add_argument("--metric", choices=["engagement", "views", "likesCount"], default="engagement")
    parser.add_argument("--top", type=int, default=5, help="Maximum accounts, ordered by best relative gain")
    parser.add_argument("--winners-per-account", type=int, default=1, help="Cap above-median winners per account (1–5)")
    parser.add_argument("--min-posts", type=int, default=3, help="Smaller samples get a warning")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--execute", action="store_true", help="Submit one potentially billable metadata request")
    parser.add_argument("--max-usd", help="Explicit user-approved Apify limit")
    args = parser.parse_args()
    try:
        run(args)
    except FileExistsError:
        parser.error("Choose a fresh --out directory.")
    except (OSError, RuntimeError, csv.Error, UnicodeError):
        parser.error("Check local files. For an attempted paid run, check Apify before any retry.")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
