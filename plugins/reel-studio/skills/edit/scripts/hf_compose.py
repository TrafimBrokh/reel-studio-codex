"""Validate editable layer data and stage portable assets for a narrated insert."""

import json
from pathlib import Path

from PIL import Image

import hf_still
import hf_timing
from hf_design import fit_size
from project import FRAME_RATES, color, frames, integer, number, string


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return data


def _fields(data, allowed, name):
    if not isinstance(data, dict) or set(data) - allowed:
        raise ValueError(f"{name} must be an object with only {', '.join(sorted(allowed))}")


def _line(value, limit, field):
    value = string(value, limit, field).strip()
    if not value.isprintable():
        raise ValueError(f"Use one printable line for {field}")
    return value


def _image(root, filename, remaining):
    # The author may reference only files in this spec's own asset tree.
    name = _line(filename, 512, "file")
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
        raise ValueError("Image paths must be relative to the spec folder")
    src = root
    for part in path.parts:
        src /= part
        if src.is_symlink():
            raise ValueError("Image paths cannot use symbolic links")
    return hf_still.read_still(src, remaining)


def _layer(layer):
    shared = {"box", "kind", "motion", "cue", "anchor", "occurrence"}
    extra = {"image": {"file", "credit"}, "bar": {"color"}, "text": {"text", "color", "size"}}
    kind = layer.get("kind") if isinstance(layer, dict) else None
    if not isinstance(kind, str) or kind not in extra:
        raise ValueError("Each layer needs kind text, image or bar")
    _fields(layer, shared | extra[kind], kind)
    box = layer.get("box")
    if not isinstance(box, list) or len(box) != 4:
        raise ValueError("Set box to [x, y, width, height] on a 1080 x 1920 stage")
    x, y, w, h = box
    integer(x, 0, 1079, "x")
    integer(y, 0, 1919, "y")
    minimum = 1 if kind == "bar" else 18
    integer(w, minimum, 1080 - x, "width inside stage")
    integer(h, minimum, 1920 - y, "height inside stage")
    motion = layer.get("motion", "rise")
    if motion not in ("rise", "wipe", "fade", "cut"):
        raise ValueError("Choose motion rise, wipe, fade or cut")
    row = dict(kind=kind, box=box, motion=motion)
    if kind == "text":
        text = _line(layer.get("text"), 64, "text")
        size = integer(layer.get("size", 96), 18, 240, "size")
        row.update(text=text, size=fit_size(text, w, h, size),
                   color=color(layer.get("color", "#FFFFFF")))
    elif kind == "bar":
        row["color"] = color(layer.get("color", "#77EBC6"))
    elif "credit" in layer:
        row["credit"] = hf_still.label(_line(layer["credit"], 240, "credit"))
    return row


def prepare(source, folder, words, at, project_fps):
    source = source.expanduser()
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 65536:
        raise ValueError("Provide a local composition JSON file up to 64 KiB")
    data = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    _fields(data, {"line", "why", "width", "fps", "duration", "background", "layers"}, "spec")
    width, rate = data.get("width", 1080), data.get("fps", 30)
    if type(width) is not int or width not in (720, 1080):
        raise ValueError("Use width 720 or 1080")
    if type(rate) is not int or rate not in FRAME_RATES:
        raise ValueError(f"Use fps from {FRAME_RATES}")
    fps = project_fps or rate
    start = frames(number(at, 0, 86400, "at"), fps)
    seconds = frames(number(data.get("duration"), 1, 10, "duration"), fps)
    layers = data.get("layers")
    if not isinstance(layers, list) or not 1 <= len(layers) <= 16:
        raise ValueError("Use 1 to 16 layers, ordered from back to front")
    spec = dict(line=_line(data.get("line"), 300, "line"), why=_line(data.get("why"), 300, "why"),
                width=width, fps=fps, duration=seconds, background=color(data.get("background", "#0B1119")),
                layers=[_layer(layer) for layer in layers])
    cues = hf_timing.resolve(layers, words, at, seconds, fps)
    remaining = hf_still.MAX_BATCH_PIXELS
    root = source.resolve().parent
    notes = []
    for index, (layer, row, cue) in enumerate(zip(layers, spec["layers"], cues), 1):
        row["cue"] = cue
        line = f'{index:02}  +{cue:.4f}s  at {start+cue:.4f}s  frame {round(cue*fps)}  {row["motion"]} {row["kind"]}'
        if "anchor" in layer:
            line += " on " + _line(layer["anchor"], 300, "anchor")
            if "occurrence" in layer:
                line += " (occurrence %d)" % layer["occurrence"]
        if row["kind"] == "image":
            img, digest, _ = _image(root, layer.get("file"), remaining)
            row["file"] = f"assets/image-{index:02}.png"
            path = folder / row["file"]
            path.parent.mkdir(mode=0o700, exist_ok=True)
            with img:
                remaining -= img.width * img.height
                img.thumbnail((1080, 1920), Image.Resampling.LANCZOS)
                img.save(path, "PNG")
            line += f'\n    {row["file"]}  input SHA-256 {digest}'
            line += "\n    " + row.get("credit", "Credit unspecified. Check the original image manifest.")
        elif row["kind"] == "text":
            line += "\n    " + row["text"]
        notes.append("    " + line)
    return spec, start, notes


def report(spec, start, notes, engine, updated):
    """Keep author-supplied text in indented Markdown code blocks."""
    delivery = ("Preview only. No video rendered." if not engine else
                f"Silent `insert.mp4` rendered with {engine}.")
    if updated:
        clip = updated["clips"][-1]
        delivery += f' Attached to `project.json` on track {clip["track"]} with volume 0.'
    return f"""# Narrated insert

## Spoken line and visual purpose

    {spec['line']}

    {spec['why']}

## Placement

Start at {start:.4f}s on the edited timeline. Duration {spec['duration']:.4f}s at {spec['fps']} fps.
{delivery}

## Layers from back to front

Times show local offset and edited time. Frame numbers start at zero.

{chr(10).join(notes)}

## Review and revision

Check image rights, visible private details, each reveal against the spoken word, contrast,
phone legibility and overlapping captions. Watch the return to footage with the original sound.

Keep `index.html` beside its local images. To revise at these resolved cues, pass
`animation.json` to `hyperframes.py compose --spec` with a fresh output folder.
After a recut, resolve the original anchored spec against the new edited transcript.
"""
