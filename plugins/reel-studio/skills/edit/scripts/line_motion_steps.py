"""A stepped route for two to four actions in the order they are spoken."""

from math import ceil

from hf_design import _font, fit_size


def layers(beats, values, colors):
    """Advance a shared spine and reveal one branch per spoken action."""
    count = len(beats)
    if not 2 <= count <= 4 or values:
        raise ValueError("Steps need two to four spoken actions and no quantities")

    # Centre the route above the caption area. Keep room for all four rises.
    pitch = {2: 352, 3: 322, 4: 264}[count]
    top = 754 - (count - 1) * pitch // 2
    spine = 80
    rows = [dict(kind="bar", box=[spine, top, 8, (count - 1) * pitch],
                 color=colors["muted"], cue=0, motion="cut")]

    # Shorten every branch increment together for long phrases, so the next
    # stop never steps backwards. Reserve a 44 px type size where possible.
    advance = 50
    for index, beat in enumerate(beats[1:], 1):
        space = 826 - ceil(_font(44).getlength(beat["text"]))
        advance = min(advance, max(0, space // index))

    # Use a shared type scale unless one unusually long action would shrink
    # every other label below 68 px. Fit each box to keep text near its branch.
    sizes = [fit_size(beat["text"], 826 - i * advance, 176, 132 - 8 * count)
             for i, beat in enumerate(beats)]
    common = max(68, min(sizes))
    for index, beat in enumerate(beats):
        cue, text = beat["cue"], beat["text"]
        y = top + index * pitch
        x = 148 + index * advance
        size = min(common, sizes[index])
        width = min(974 - x, max(64, ceil(_font(size).getlength(text) * 1.09)))

        # One shared rail, N-1 activated segments and three layers per stop.
        # The last stop completes the path even when narration starts late.
        if index:
            rows.append(dict(kind="bar", box=[spine, y - pitch, 8, pitch],
                             color=colors["accent"], cue=cue, motion="fade"))
        rows.extend([
            dict(kind="bar", box=[spine, y - 4, x - spine - 24, 8],
                 color=colors["accent"], cue=cue, motion="wipe"),
            dict(kind="bar", box=[spine - 14, y - 18, 36, 36],
                 color=colors["accent"], cue=cue, motion="cut"),
            dict(kind="text", text=text, box=[x, y - 88, width, 176], size=size,
                 color=colors["ink"], cue=cue, motion="rise"),
        ])
    return rows
