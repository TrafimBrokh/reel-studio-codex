"""Horizontal comparison bars for the HyperFrames vertical stage."""
from hf_design import fit_size, label, panel


_STYLE = """<style>
.chart-track {
  position: absolute; left: 8px; right: 8px;
  background: var(--line); border-radius: 0 10px 10px 0;
}
.chart-fill {
  height: 100%; background: var(--accent); border-radius: inherit;
  transform-origin: left center;
  animation: chart-grow .42s cubic-bezier(.15,.65,.25,1) both;
}
@keyframes chart-grow { from { transform: scaleX(0) } to { transform: scaleX(1) } }
</style>"""


def _measurement(item):
    """Keep the supplied precision, omitting a redundant decimal on whole numbers."""
    value, unit = item["value"], item.get("unit", "")
    digits = str(value or 0).removesuffix(".0")
    if unit in ("$", "£", "€", "¥", "₹"):
        return unit + digits
    space = "" if unit in ("", "%", "°", "x", "×") else " "
    return digits + space + unit


def draw(items, accent, ink):
    """Reveal each row at its narration cue on a shared zero-based scale."""
    maximum = max(item["value"] for item in items) or 1
    if items[0].get("unit") == "%":
        maximum = max(100, maximum)

    # Keep bars aligned even when only some rows have detail text.
    pitch = min(320, 1040 // len(items))
    line, bar = round(pitch * .30), round(pitch * .19)
    height = line + 12 + bar + (60 if any(item.get("detail") for item in items) else 0)
    top = (1040 - pitch * (len(items) - 1) - height) // 2
    values = [_measurement(item) for item in items]
    value_width = 360 if max(map(len, values)) > 16 else 298
    name_width = 840 - value_width
    name_size = min(fit_size(item["label"], name_width, line, min(64, line - 10)) for item in items)
    value_size = min(fit_size(value, value_width, line, min(72, line - 8)) for value in values)
    rows = [_STYLE]
    for i, item in enumerate(items):
        cue = item["cue"]
        width = 100 * (item["value"] / maximum)
        content = label(item["label"], 8, 0, name_width, line, name_size, color=ink)
        content += label(values[i], 872 - value_width, 0, value_width, line, value_size,
                         color=accent, align="right")
        content += (
            f'<div class="chart-track" aria-hidden="true" style="top:{line + 12}px;height:{bar}px">'
            f'<div class="chart-fill" style="width:{width:.6f}%;animation-delay:{cue}s"></div></div>'
        )
        if item.get("detail"):
            content += label(item["detail"], 8, height - 48, 864, 48, 36, color=ink)
        rows.append(panel(content, 0, top + i * pitch, 880, height, cue=cue))
    return "\n".join(rows)
