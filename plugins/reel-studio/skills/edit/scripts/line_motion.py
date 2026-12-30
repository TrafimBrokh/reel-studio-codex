"""Compose one silent animation from an exact phrase in edited narration."""

import argparse
import json
from math import ceil
from pathlib import Path
import subprocess
import tempfile
import unicodedata

from PIL import features
import hyperframes
from hf_design import _font
from project import FRAME_RATES, color


def _palette(background, accent):
    def luminance(rgb):
        channels = (int(rgb[i:i+2], 16) / 255 for i in (1, 3, 5))
        return sum(w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
                   for v, w in zip(channels, (.2126, .7152, .0722)))

    bg = luminance(color(background))
    fg = luminance(color(accent))
    if (max(bg, fg) + .05) / (min(bg, fg) + .05) < 3:
        raise ValueError("Choose an accent with at least 3:1 contrast against the background")
    ink = "#FFFFFF" if bg < .18 else "#000000"
    muted = "#" + "".join(f"{round((int(background[i:i+2], 16)+int(ink[i:i+2], 16))/2):02X}"
                          for i in (1, 3, 5))
    return dict(background=background, accent=accent, ink=ink, muted=muted)


def _phrase(words, colors):
    """Balance spoken rows by measured glyph width. Preserve each word onset."""
    if len(words) > 16:
        raise ValueError("Choose a phrase with up to 16 timed words, or select individual beats")
    widths = [max(20, ceil(_font(100).getlength(w["text"]))) for w in words]
    rows = [list(range(len(words)))]
    # Split the widest line into two balanced runs. Never split a word.
    while len(rows) < 5:
        def span(row):
            return sum(widths[i] for i in row) + 38 * (len(row) - 1)

        widest = max(rows, key=span)
        if span(widest) <= 810 or len(widest) == 1:
            break
        cut = min(range(1, len(widest)), key=lambda k: abs(span(widest[:k]) - span(widest[k:])))
        index = rows.index(widest)
        rows[index:index+1] = [widest[:cut], widest[cut:]]

    direction = next((unicodedata.bidirectional(c) for w in words for c in w["text"]
                      if unicodedata.bidirectional(c) in ("R", "AL", "L")), "L")
    result = []
    pitch = min(248, 980 // len(rows))
    for j, row in enumerate(rows):
        size = min(190, int(pitch * .75), int(82000 / span(row)))
        if size < 24:
            raise ValueError("Choose a shorter line for readable typography")
        gap = round(.34 * size)
        boxes = [ceil(widths[i] * size / 94) + 2 for i in row]
        x = (1080 - sum(boxes) - gap * (len(row) - 1)) // 2
        y = 792 - pitch * len(rows) // 2 + pitch * j
        for i, width in zip(row, boxes):
            left = x if direction == "L" else 1080 - x - width
            result.append(dict(kind="text", text=words[i]["text"], box=[left, y, width, pitch],
                               cue=words[i]["cue"], size=size, motion="rise" if j % 2 == 0 else "fade",
                               color=colors["accent" if i == len(words) - 1 else "ink"]))
            x += width + gap
    return result


def _visual(mode, line, colors, folder):
    beats = line["beats"]
    if mode == "phrase":
        return _phrase(line["words"], colors), "Reveal the selected words as they are spoken."
    if mode == "steps":
        import line_motion_steps
        return line_motion_steps.layers(beats, [], colors), "Trace the selected actions in spoken order."
    from line_motion_facts import quantities
    values = quantities(beats, mode)
    if mode == "compare":
        import line_motion_compare
        return line_motion_compare.layers(beats, values, colors), "Compare the spoken values on a shared scale."
    import line_motion_progress
    return (line_motion_progress.layers(beats, values, colors, folder=folder),
            "Connect the spoken percentages on a scale from zero to one hundred.")


def build(args):
    from line_motion_words import select

    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("Choose a fresh output directory")
    if args.project and (args.fps or args.html_only):
        raise ValueError("A project supplies its frame rate and requires a rendered clip")
    low, high = dict(phrase=(0, 0), steps=(2, 4), compare=(2, 2), progress=(2, 2))[args.mode]
    if not low <= len(args.beat) <= high:
        raise ValueError(f"Use {low} to {high} --beat arguments for {args.mode}")
    palette = _palette(args.background, args.accent)
    project = hyperframes._edit(args.project)[2] if args.project else None
    fps = project["fps"] if project else (args.fps or 30)
    end_limit = max(c["at"] + c["duration"] for c in project["clips"]) if project else None
    line = select(args.words, args.line, args.occurrence, args.beat, fps,
                  numeric=args.mode in ("compare", "progress"), end_limit=end_limit)
    line.update(mode=args.mode, fps=fps, width=args.width, colors=palette)
    if args.occurrence is not None:
        line["occurrence"] = args.occurrence
    if (args.offline and not features.check("raqm")
            and any(unicodedata.bidirectional(c) in ("R", "AL") for c in line["line"])):
        raise ValueError("RTL text needs Pillow with RAQM or native HyperFrames. Use --html-only to preview.")
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)
        layers, why = _visual(args.mode, line, palette, folder)
        spec = dict(line=line["line"], why=why, width=args.width, fps=fps, duration=line["duration"],
                    background=args.background, layers=layers)
        source = folder / "beat.json"
        source.write_text(json.dumps(spec, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        return hyperframes.compose(source, out, at=line["at"], project=args.project, line=line,
                                   html_only=args.html_only, offline=args.offline)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--words", type=Path, required=True, help="Edited transcript with word times")
    parser.add_argument("--line", required=True, help="Contiguous spoken line to illustrate")
    parser.add_argument("--occurrence", type=int, help="One-based match index for repeated lines")
    parser.add_argument("--mode", choices=("phrase", "steps", "compare", "progress"), default="phrase")
    parser.add_argument("--beat", action="append", default=[], help="Exact subphrase, repeat in spoken order")
    parser.add_argument("--width", type=int, choices=(720, 1080), default=1080)
    parser.add_argument("--fps", type=int, choices=sorted(FRAME_RATES), help="Standalone rate, default 30")
    parser.add_argument("--accent", default="#83FACC")
    parser.add_argument("--background", default="#101925")
    parser.add_argument("--project", type=Path, help="Place at the matched time in a copy of this edit")
    parser.add_argument("--out", required=True, type=Path, help="Fresh private output directory")
    render = parser.add_mutually_exclusive_group()
    render.add_argument("--html-only", action="store_true", help="Generate editable assets without a movie")
    render.add_argument("--offline", action="store_true", help="Use Pillow and FFmpeg instead of HyperFrames")
    args = parser.parse_args()
    try:
        print(build(args))
    except (OSError, RuntimeError, subprocess.SubprocessError):
        parser.error("Check input paths, output permissions and local renderer availability")
    except (ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
