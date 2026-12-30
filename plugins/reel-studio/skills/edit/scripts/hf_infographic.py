"""Staggered stat rows with vector icons and optional percentage gauges."""
import re

from hf_design import label, panel


def _glyph(item, index):
    """Choose from local paths only. Unknown metrics get a neutral geometric motif."""
    name = item["label"].casefold()
    if re.search(r"[$€£¥₹₽]", item["value"]):
        return "M5 11H43V37H5Z M5 19H43 M12 30H21"
    if re.search(r"\b(view|impression|просмотр|показ)", name):
        return "M3 24Q24 -5 45 24Q24 53 3 24Z M31 24a7 7 0 1 1-14 0a7 7 0 1 1 14 0"
    if re.search(r"\b(follow|subscriber|audience|user|подпис|аудитор|пользоват)", name):
        return "M24 15a7 7 0 1 1-14 0a7 7 0 1 1 14 0 M4 39a13 13 0 0 1 26 0 M36 15V29M29 22H43"
    if re.search(r"\b(time|hour|minute|duration|время|час|минут)", name):
        return "M42 24a18 18 0 1 1-36 0a18 18 0 1 1 36 0 M24 13V24L32 29"
    if re.search(r"\b(likes?\b|нравится|лайк)", name):
        return "M24 41C19 35 5 27 5 18C5 6 19 4 24 14C29 4 43 6 43 18C43 27 29 35 24 41Z"
    motifs = (
        "M24 4Q26 22 44 24Q26 26 24 44Q22 26 4 24Q22 22 24 4Z",
        "M24 5L44 16L24 27L4 16Z M4 24L24 35L44 24 M4 32L24 43L44 32",
        "M24 4V44M4 24H44M10 10L38 38M10 38L38 10",
    )
    return motifs[index % len(motifs)]


def _icon(item, index, size, y):
    # Only unsigned percentages in range represent a fraction of a whole.
    arc = ""
    match = re.fullmatch(r"([0-9]+(?:[.,][0-9]+)?) *%", item["value"])
    if match:
        percent = float(match[1].replace(",", "."))
        if 0 < percent <= 100:
            arc = (f'<circle cx="50" cy="50" r="44" fill="none" stroke="var(--accent)" '
                   f'stroke-width="5" pathLength="100" stroke-dasharray="100" '
                   f'stroke-dashoffset="{100 - percent:.6f}" transform="rotate(-90 50 50)" '
                   f'style="animation:gauge .44s ease-out {item["cue"]}s both"/>')
    return (
        f'<svg aria-hidden="true" viewBox="0 0 100 100" width="{size}" height="{size}" '
        f'style="position:absolute;left:34px;top:{y}px">'
        '<circle cx="50" cy="50" r="44" fill="var(--accent)" fill-opacity=".08" '
        'stroke="var(--line)" stroke-width="5"/>'
        f'{arc}<path d="{_glyph(item, index)}" transform="translate(26 26)" fill="none" '
        'stroke="var(--accent)" stroke-linecap="round" stroke-linejoin="round" stroke-width="3"/>'
        '</svg>'
    )


def draw(items, accent, ink):
    rows = ['<style>@keyframes gauge{from{stroke-dashoffset:100}}</style>']
    tall = len(items) == 2
    height, gap, size = (426, 36, 212) if tall else (310, 24, 166)
    top = (1040 - len(items) * height - (len(items) - 1) * gap) // 2
    x = size + 72
    for i, item in enumerate(items):
        detail = item.get("detail")
        center = (height - (78 if detail else 0)) // 2
        line = 158 if tall else 124
        content = _icon(item, i, size, center - size // 2)
        content += label(item["label"], x, center - line // 2 - 30, 844 - x, 60, 44)
        content += label(item["value"], x, center - line // 2 + 30, 844 - x, line,
                         line - 20, color=accent)
        if detail:
            content += (f'<div style="position:absolute;left:36px;width:804px;top:{height - 80}px;'
                        'border-top:2px solid var(--line)"></div>')
            content += label(detail, 36, height - 79, 804, 74, 34, color=ink)
        rows.append(panel(content, 0, top + i * (height + gap), 880, height, cue=item["cue"],
                          style="border-radius:32px;background:var(--tile);border:2px solid var(--line)"))
    return "".join(rows)
