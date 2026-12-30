"""Generate a local HyperFrames document from a normalized animation spec."""

from html import escape
import re
from string import Template

from project import color


# Keep the entire scene on one CSS clock. HyperFrames seeks each animation via
# the Web Animations API. "both" preserves its pre-cue state on backwards seeks.
_PAGE = Template("""<!doctype html>
<html lang="$lang">
<head>
<meta charset="utf-8">
<link rel="icon" href="data:,">
<title>$line</title>
<meta name="description" content="$why">
<style>
@font-face {
  font-family: ReelLocal; font-weight: 700;
  src: local("Arial Bold"), local("DejaVu Sans Bold");
}
body { margin: 0 }
main {
  position: relative; overflow: hidden; background: $background;
  width: ${width}px; height: ${height}px;
}
.stage {
  position: absolute; width: 1080px; height: 1920px;
  transform-origin: top left; transform: scale($scale);
}
.layer {
  position: absolute;
  /* Linear time on x and a cubic ease-out on y, matching animate.ease. */
  animation: fade .32s cubic-bezier(.33333333, 1, .66666667, 1) both;
}
.text { font: 700 96px ReelLocal, sans-serif; text-align: center; white-space: pre }
.image { object-fit: contain; object-position: center }
.rise { animation-name: rise }
.wipe { animation-name: wipe }
.cut { animation-duration: 0s }
@keyframes fade { from { opacity: 0 } to { opacity: 1 } }
@keyframes rise {
  from { opacity: 0; transform: translateY(28px) }
  to { opacity: 1; transform: translateY(0) }
}
@keyframes wipe {
  from { clip-path: inset(0 100% 0 0) }
  to { clip-path: inset(0) }
}
</style>
</head>
<body>
<main data-composition-id="insert" data-no-timeline data-start="0" data-fps="$fps"
  data-width="$width" data-height="$height" data-duration="$duration">
  <div class="stage">
$layers
  </div>
</main>
</body>
</html>
""")


def _layer(layer):
    x, y, width, height = layer["box"]
    kind = layer["kind"]
    classes = escape(f'layer {kind} {layer["motion"]}')
    style = (f'left:{x:d}px;top:{y:d}px;width:{width:d}px;height:{height:d}px;'
             f'animation-delay:{layer["cue"]:.8f}s;')
    if kind == "image":
        path = layer["file"]
        if not re.fullmatch(r"assets/image-[0-9]+\.png", path):
            raise ValueError("Expected a packaged PNG for an image layer")
        return f'<img class="{classes}" style="{style}" src="{path}" alt="">'
    ink = color(layer["color"])
    if kind == "text":
        style += f'color:{ink};font-size:{layer["size"]:d}px;line-height:{height:d}px;'
        content = escape(layer["text"])
    elif kind == "bar":
        style += f'background:{ink};'
        content = ""
    else:
        raise ValueError("Unsupported animation layer")
    return f'<div class="{classes}" style="{style}">{content}</div>'


def markup(spec):
    """Use a fixed design grid and preserve the source layer order for stacking."""
    width = spec["width"]
    return _PAGE.substitute(
        lang="ru" if any("А" <= c <= "я" for c in spec["line"]) else "en",
        line=escape(spec["line"]), why=escape(spec["why"]),
        width=f"{width:d}", height=f"{width*16//9:d}", scale=width/1080,
        duration=f'{spec["duration"]:.8f}', fps=f'{spec["fps"]:d}',
        background=color(spec["background"]),
        layers="\n".join("    " + _layer(layer) for layer in spec["layers"]),
    )
