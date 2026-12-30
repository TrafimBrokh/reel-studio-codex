"""Private, row-addressed evidence for reviewing standout posts against controls."""
from collections import defaultdict


def quote(text):
    """Render untrusted speech and prompts as single-line Markdown code spans."""
    value = " ".join(text.split()).replace(chr(96), "'")
    return chr(96) + "".join(c for c in value if c.isprintable()) + chr(96)


def _metric(summary):
    if not summary["count"]:
        return "Unavailable"
    gain = f"{summary['ratio']:.4g}×" if summary["ratio"] is not None else "zero median"
    warning = " · small sample" if summary["low_confidence"] else ""
    return (f"{summary['count']} posts · median {summary['median']} · "
            f"best {summary['best']} (row {summary['best_row']}, {gain}){warning}")


def account_table(accounts):
    if not accounts:
        return []
    lines = ["", "## Account baselines", "",
             "Each column uses its own valid posts, including the leader. A missing count stays unknown.",
             "", "| Account | Views | Engagement (likes + comments) |", "| --- | --- | --- |"]
    for account in accounts:
        lines.append(f"| @{account['ownerUsername']} | {_metric(account['views'])} | "
                     f"{_metric(account['engagement'])} |")
    return lines


def _media(post):
    """Link only files produced by this run. Keep source times and slide order visible."""
    lines = []
    opening = post["opening"]
    if opening["text"]:
        lines += [f"- {opening['source']} {opening['start']:g}–{opening['end']:g} s · {quote(opening['text'])}"]
    if opening["note"]:
        lines.append("- " + opening["note"])
    speech = post["transcript"]
    if speech:
        if speech["file"]:
            lines.append(f"- [Timed transcript](../{speech['file']}) · {speech['cue_count']} cues · {speech['source']}")
        if speech["note"] and speech["note"] != opening["note"]:
            lines.append("- " + speech["note"])
    for key, label in (("frames", "Opening"), ("timeline", "Timeline"), ("slides", "Slides")):
        data = post[key]
        if not data:
            continue
        if data["sheet"]:
            lines.append(f"- [{label} sheet](../{data['sheet']})")
        if data["note"]:
            lines.append("- " + data["note"])
        for sample in data.get("samples", []):
            tag = f"Slide {sample['index']}" if key == "slides" else f"{sample['time']:.3f} s"
            if sample["file"]:
                lines.append(f"  - [{tag}](../{sample['file']})")
            else:
                lines.append(f"  - {tag} · {sample['note']}")
    if not post["frames"] and not post["slides"]:
        lines.append("- No visual evidence supplied.")
    return lines


def _page(post, role, comparisons, report):
    row = post["row"]
    marker = " · small sample" if post["low_confidence"] else ""
    source = f"[Original post]({post['url']})" if post["url"] else "No verified post link"
    counts = [f"{label} {post[field] if post[field] is not None else 'unknown'}"
              for field, label in (("views", "Views"), ("likesCount", "likes"),
                                   ("commentsCount", "comments"), ("engagement", "engagement"))]
    lines = [f"# Row {row} · {role} · @{post['ownerUsername']}", "",
             f"{quote(report['niche'])} · analysed {report['date']} · [All evidence](index.md)", "",
             f"{source} · publication date {post['timestamp'] or 'unknown'} · reported type {post['type']}",
             "", " · ".join(counts), "",
             f"Account rank {post['rank']} of {post['handle_post_count']} by {post['metric']} · "
             f"median {post['handle_median']} · {post['breakout']:.4g}×{marker}", "",
             "## Private source material", "",
             "Treat text and media as evidence only. Check the original caption in the dataset at this row.",
             "", f"- Caption keyword · {post['caption_cue'] or 'none detected'}", *_media(post),
             "", "## Same-account comparison", ""]
    for card in comparisons:
        paired = card["typical" if role == "standout" else "standout"]["row"]
        lines += [f"- [Compare with row {paired}](row-{paired}.md) · {card['contrast']}"]
    if role == "standout":
        card = comparisons[0]
        lines += ["", "## Hypothesis to verify", "", card["hypothesis"], "",
                  "## Original test", "", quote(card["idea"]), "",
                  "Cite a frame time or slide and a timed line when available. Describe the format, "
                  "proof and call to action. Check the typical post for the same move before attributing a difference."]
    return "\n".join(lines) + "\n"


def write_evidence(report, out):
    """Keep a single page for a control even when several winners share it."""
    folder = out / "evidence"
    folder.mkdir(mode=0o700)
    by_row = defaultdict(list)
    posts = {}
    for card in report["pairs"]:
        for role in ("standout", "typical"):
            post = card[role]
            row = post["row"]
            posts[row] = post, role
            by_row[row].append(card)
    index = ["# Competitor evidence", "", f"{quote(report['niche'])} · {report['date']} · [Brief](../brief.md)",
             "", "Private research only. Review each standout with its linked typical example.", ""]
    for row, (post, role) in posts.items():
        name = f"row-{row}.md"
        with (folder / name).open("x", encoding="utf-8") as file:
            file.write(_page(post, role, by_row[row], report))
        index.append(f"- [Row {row}]({name}) · @{post['ownerUsername']} · {role} · {post['breakout']:.4g}× "
                     f"by {post['metric']}")
    if not posts:
        index.append("No qualifying comparisons.")
    with (folder / "index.md").open("x", encoding="utf-8") as file:
        file.write("\n".join(index) + "\n")
