"""A portrait comparison with a common type scale and optional measured bars."""
import re

from hf_design import fit_size, label, panel

_MEASURE = re.compile(r"([0-9]+(?:\.[0-9]+)?) *(%|×|x|ms|s|min|h|km|kg|GB|мс|с|мин|ч|км|кг|ГБ)")


def _fractions(items):
    """Draw a common scale only when both values explicitly share a unit."""
    numbers = []
    unit = None
    for item in items:
        match = _MEASURE.fullmatch(item["value"])
        if not match or (unit and match[2] != unit):
            return None
        unit = match[2]
        numbers.append(float(match[1]))
    maximum = max(numbers)
    if unit == "%":
        maximum = max(maximum, 100)
    return [value / (maximum or 1) for value in numbers]


def draw(items, accent, ink):
    fractions = _fractions(items)
    has_detail = any(item.get("detail") for item in items)
    top = 26 + (0 if has_detail else 32) + (0 if fractions else 16)
    # Keep both values on one type scale, even for dramatically different lengths.
    size = min(fit_size(item["value"], 792, 172, 156) for item in items)
    rows = []
    for i, item in enumerate(items):
        color = "var(--accent)" if i else "var(--ink)"
        content = (
            f'<div style="position:absolute;left:42px;top:{top+16}px;width:28px;height:28px;'
            f'border-radius:50%;border:5px solid {color};background:{color if i else "transparent"}"></div>'
            + label(item["label"], 92, top, 742, 60, 48)
            + label(item["value"], 42, top+72, 792, 172, size, color=color)
        )
        if item.get("detail"):
            content += label(item["detail"], 42, top+248, 792, 60, 38)
        if fractions:
            content += (
                '<div style="position:absolute;left:42px;top:354px;width:792px;height:18px;'
                'border-radius:9px;overflow:hidden;background:var(--line)">'
                f'<div style="width:{fractions[i]*100:.5f}%;height:100%;background:{color};'
                f'transform-origin:left;animation:compareFill .4s ease-out {item["cue"]}s both"></div></div>'
            )
        rows.append(panel(content, 0, 20+i*448, 880, 412, cue=item["cue"],
                          style="border-radius:32px;background:var(--tile);border:2px solid var(--line);"))
    css = "<style>@keyframes compareFill{from{transform:scaleX(0)}}</style>" if fractions else ""
    return css + "".join(rows)
