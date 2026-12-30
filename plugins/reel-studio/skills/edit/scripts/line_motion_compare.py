"""Compare two spoken quantities on a shared linear scale."""

from hf_design import fit_size


def layers(beats, values, colors):
    """Reveal each measurement on its word, then connect the two endpoints."""
    left, span = 115, 850
    top, bottom, thickness = 500, 900, 140
    peak = max(values)
    widths = [round(span * (value / peak)) if peak else 0 for value in values]
    # Use one type size so that label size never suggests relative magnitude.
    size = min(fit_size(beat["text"], span, 210, 180) for beat in beats)
    result = []

    def rule(box, cue, color="muted", motion="fade"):
        result.append(dict(kind="bar", box=box, color=colors[color], motion=motion, cue=cue))

    # Establish both empty tracks before the first number is spoken.
    rule([left - 5, top - 15, 5, bottom + thickness - top + 30], 0, motion="cut")
    for y in (top, bottom):
        rule([left, y + thickness // 2 - 1, span, 2], 0, motion="wipe")

    for beat, width, y, text_y, color in zip(
            beats, widths, (top, bottom), (250, 1080), ("ink", "accent")):
        result.append(dict(kind="text", text=beat["text"].rstrip(".,!?:;"), size=size, color=colors[color],
                           box=[left, text_y, span, 210], motion="rise", cue=beat["cue"]))
        # A zero-length bar has no fill. Its spoken value remains visible.
        if width:
            rule([left, y, width, thickness], beat["cue"], color, "wipe")

    # Bend the connector through the exact difference, including decreases.
    # Equal measurements share a straight vertical edge.
    cue = beats[1]["cue"]
    a, b = (left + width for width in widths)
    start = top + thickness
    middle = (start + bottom) // 2
    if a == b:
        rule([a - 2, start, 4, bottom - start], cue)
    else:
        rule([a - 2, start, 4, middle - start], cue)
        rule([min(a, b) - 2, middle - 2, abs(b - a) + 4, 4], cue)
        rule([b - 2, middle, 4, bottom - middle], cue)
    return result
