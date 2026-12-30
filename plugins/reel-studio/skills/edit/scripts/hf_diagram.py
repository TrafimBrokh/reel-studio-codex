"""A portrait process diagram with one numbered stop per spoken cue."""

from hf_design import fit_size, label, panel


def draw(items, accent, ink):
    pitch = min(360, 1040 // len(items))
    mid = pitch // 2
    top = (1040 - pitch * len(items)) // 3
    radius = min(60, pitch // 4)
    size = min(fit_size(item["label"], 694, 88, 70) for item in items)
    small = min(36, max(18, round(size * .8)))
    for item in items:
        if item.get("detail"):
            small = fit_size(item["detail"], 694, 52, small)
    links, rows = [], []
    for i, item in enumerate(items):
        y = top + pitch * i
        cue = item["cue"]
        if i:
            # Draw the incoming arrow independently of the moving text panel.
            start = y + mid - pitch + radius + 16
            end = y + mid - radius - 16
            links.append(
                f'<path d="M78 {start} V{end} l-13 -13 13 13 13 -13" pathLength="1" '
                f'stroke-dasharray="1" style="animation:flow-link .28s ease-out {cue}s both"/>'
            )
        node = (
            f'<svg width="156" height="{pitch}" style="position:absolute;inset:0" '
            'aria-hidden="true" fill="var(--accent)" stroke="var(--accent)">'
            f'<circle cx="78" cy="{mid}" r="{radius}" fill-opacity=".09" stroke-width="4"/>'
        )
        if i == len(items) - 1:
            node += f'<circle cx="78" cy="{mid}" r="{radius-9}" fill-opacity=".12" stroke="none"/>'
        node += '</svg>' + label(f"{i+1:02d}", 0, 0, 156, pitch, radius - 6, align="center")
        detail = item.get("detail")
        node += label(item["label"], 176, mid - (66 if detail else 44), 694, 88, size)
        if detail:
            node += label(detail, 176, mid + 24, 694, 52, small)
        rows.append(panel(node, 0, y, 880, pitch, cue=cue))
    return (
        '<style>@keyframes flow-link { from { opacity: 0; stroke-dashoffset: 1 } }</style>'
        '<svg width="880" height="1040" style="position:absolute;inset:0" '
        'aria-hidden="true" fill="none" stroke="var(--accent)" stroke-width="5" '
        'stroke-linecap="round" stroke-linejoin="round">'
        + "".join(links) + "</svg>" + "".join(rows)
    )
