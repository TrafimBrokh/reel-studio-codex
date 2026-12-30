"""A settings panel with timed taps, switches and a segmented progress rail."""

from hf_design import label, panel


_STYLE = """<style>
.walk-meter {position:absolute;top:50px;left:48px;right:48px;display:flex;gap:14px}
.walk-meter span {flex:1;background:var(--line);border-radius:8px;overflow:hidden}
.walk-meter span::after {content:"";display:block;height:12px;background:var(--accent);
  transform-origin:left;animation:walk-fill .34s ease-out var(--tap) both}
.walk-row {position:absolute;left:16px;right:16px}
.walk-row::before {content:"";position:absolute;inset:6px 0;background:var(--accent);
  border-radius:28px;animation:walk-flash .46s ease-out var(--tap) both}
.walk-row + .walk-row::after {content:"";position:absolute;top:0;left:32px;right:32px;
  height:2px;background:var(--line)}
.walk-switch {position:absolute;right:32px;top:calc(50% - 36px);width:128px;height:72px;
  border-radius:40px;background:var(--line)}
.walk-switch::before {content:"";position:absolute;inset:0;border-radius:inherit;
  border:4px solid var(--accent);animation:walk-on .2s ease-out var(--tap) both}
.walk-switch::after {content:"";position:absolute;left:-32px;top:-32px;width:128px;height:128px;
  border:4px solid var(--accent);border-radius:50%;animation:walk-tap .44s ease-out var(--tap) both}
.walk-switch svg {position:absolute;top:10px;left:10px;width:52px;height:52px;
  animation:walk-slide .28s cubic-bezier(.22,.85,.25,1.12) var(--tap) both}
.walk-switch path {animation:walk-on .18s ease-out calc(var(--tap) + .13s) both}
@keyframes walk-on {from {opacity:0} to {opacity:1}}
@keyframes walk-fill {from {transform:scaleX(0)} to {transform:scaleX(1)}}
@keyframes walk-flash {0% {opacity:0} 24% {opacity:.24} 100% {opacity:.035}}
@keyframes walk-tap {
  0% {transform:scale(.3);opacity:0}
  12% {opacity:1}
  100% {transform:scale(1.45);opacity:0}
}
@keyframes walk-slide {
  from {transform:translateX(0);fill:var(--ink);opacity:.68}
  to {transform:translateX(56px);fill:var(--accent);opacity:1}
}
</style>"""


def draw(items, accent, ink):
    """Keep the controls readable throughout. Each cue triggers one tap."""
    row_height = min(260, 840 // len(items))
    height = 114 + len(items) * row_height
    meter, rows = [], []
    for i, item in enumerate(items):
        delay = f'--tap:{item["cue"]:.8f}s'
        meter.append(f'<span style="{delay}"></span>')
        middle = row_height // 2
        detail = item["detail"]
        title_y = middle - (64 if detail else 36)
        copy = label(item["label"], 32, title_y, 610, 72, 54)
        if detail:
            copy += label(detail, 32, middle + 14, 610, 50, 34)
        rows.append(
            f'<div class="walk-row" style="top:{90 + i * row_height}px;height:{row_height}px;{delay}">'
            f'{copy}<div class="walk-switch" aria-hidden="true">'
            '<svg viewBox="0 0 52 52"><circle cx="26" cy="26" r="26"/>'
            '<path d="M14 26l8 8 16-17" stroke="var(--base)" stroke-width="5" '
            'stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg></div></div>')
    controls = '<div class="walk-meter">' + ''.join(meter) + '</div>' + ''.join(rows)
    return _STYLE + panel(controls, 0, (1040 - height) // 2, 880, height,
                          style="border-radius:44px;background:var(--tile);border:2px solid var(--line);")
