"""Place word-highlighted phrase overlays on a copy of a Reel Studio project."""
import argparse
import json
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from animate import FONTS
from caption_emphasis import accents, normalize, poses, vocabulary
from mix import HZ
from project import color, frames, integer, number, string, validate
from tracks import bus
from transcribe import srt_stamp

DEFAULT = dict(color="#FFFFFF", highlight="#7BFFCC", stroke="#11141C",
               size=.075, y=.71, group=4, uppercase=False, emphasis=False, keywords=[],
               emphasis_color="#FFD05C", emphasis_size=1.22, pop=True, hold=True)


def style(values):
    if not isinstance(values, dict) or set(values) - DEFAULT.keys():
        raise ValueError(f"Expected style fields from {list(DEFAULT)}")
    s = {**DEFAULT, **values}
    for key in ("color", "highlight", "stroke", "emphasis_color"):
        color(s[key])
    number(s["emphasis_size"], 1.05, 1.6, "emphasis_size")
    if any(type(s[k]) is not bool for k in ("emphasis", "pop", "hold")):
        raise ValueError("Use booleans for emphasis, pop and hold")
    if not isinstance(s["keywords"], list) or len(s["keywords"]) > 256:
        raise ValueError("Provide up to 256 keywords as a list")
    s["keywords"] = [string(t, 256, "keyword").strip() for t in s["keywords"]]
    if any(len(t.split()) != 1 or not normalize(t) for t in s["keywords"]):
        raise ValueError("Give each keyword as a single word")
    if (s["emphasis"] or s["keywords"]) and s["emphasis_color"].lower() in (
            s["highlight"].lower(), s["color"].lower()):
        raise ValueError("Choose a distinct emphasis color")
    number(s["size"], .02, .2, "size")
    number(s["y"], .1, .9, "y")
    integer(s["group"], 1, 8, "group")
    if type(s["uppercase"]) is not bool or s["color"].lower() == s["highlight"].lower():
        raise ValueError("Use a boolean uppercase and distinct text and highlight colors")
    return s


def read_words(raw):
    if not isinstance(raw, list) or not raw:
        raise ValueError("Expected an array of timed words")
    words = []
    for item in raw:
        if not isinstance(item, dict) or not {"start", "end", "text"} <= item.keys():
            raise ValueError("Each word needs start, end and text")
        for field in ("breakBefore", "accent"):
            if field in item and type(item[field]) is not bool:
                raise ValueError(f"{field} must be a boolean")
        start = number(item["start"], 0, 86400, "start")
        end = number(item["end"], start, 86400, "end")
        text = string(item["text"], 256, "text")
        if words and start < words[-1]["start"]:
            raise ValueError("Sort words by start time")
        words.append(dict(item, text=" ".join(text.split())))
    return words


def audible_spans(clip):
    """Split only at sustained zero gain, using the mixer's clip-local sample clock."""
    points = {0: clip["volume"]}
    for key in clip.get("keyframes", ()):
        if "volume" in key:
            points[round(key["t"]*HZ)] = key["volume"]
    if len(points) == 1:
        if points[0]:
            yield clip
        return
    last = round(clip["duration"]*HZ)
    points.setdefault(last, points[max(points)])
    ticks = sorted(points)
    runs = []
    for left, right in zip(ticks, ticks[1:]):
        # A linear ramp is audible between endpoints if either endpoint is positive.
        if not (points[left] or points[right]):
            continue
        if runs and runs[-1][1] == left:
            runs[-1][1] = right
        else:
            runs.append([left, right])
    for left, right in runs:
        begin = left/HZ
        end = clip["duration"] if right == last else right/HZ
        yield dict(clip, at=clip["at"]+begin, duration=end-begin,
                   offset=clip["offset"]+begin*clip["speed"])


def on_timeline(words, clips, source):
    """Keep words intersecting audible spans, joining both sides of a split."""
    if source is None:
        return words
    source = str(source.expanduser().resolve(strict=True))
    spans = [span for c in clips if c.get("path") == source
             and c["kind"] in ("video", "audio") for span in audible_spans(c)]
    spans.sort(key=lambda c: c["at"])
    mapped = []
    for word in words:
        previous = None
        for c in spans:
            a, speed = c["offset"], c["speed"]
            b = a + c["duration"]*speed
            if a <= word["start"] < b or word["start"] < a < word["end"]:
                start = c["at"]+(max(a,word["start"])-a)/speed
                end = c["at"]+(min(b,word["end"])-a)/speed
                if previous and abs(previous["end"]-start) < 1e-6 and word["start"] < a:
                    previous["end"] = end
                    continue
                previous = dict(word, start=start, end=end)
                mapped.append(previous)
    return sorted(mapped, key=lambda w: w["start"])


def phrases(words, fps, limit, count):
    """Quantize once, merging recognition tokens that share a frame."""
    items = []
    for word in words:
        start = round(frames(word["start"], fps)*fps)
        if start >= limit:
            if word["start"] > limit/fps + .001:
                raise ValueError("Words extend beyond project. Check --source and the selected audio.")
            start = limit - 1
        end = min(limit, max(start+1, round(frames(word["end"], fps)*fps)))
        if items and items[-1]["start"] == start:
            items[-1]["text"] += " " + word["text"]
            for field in ("breakBefore", "accent"):
                if word.get(field):
                    items[-1][field] = True
            items[-1]["end"] = max(items[-1]["end"], end)
            continue
        if items:
            items[-1]["end"] = min(items[-1]["end"], start)
        items.append(dict(word, start=start, end=end))
    if not items:
        raise ValueError("No matching words in audible clips")
    group = []
    for w in items:
        if group and (w.get("breakBefore") or len(group) >= count or w["start"]-group[-1]["end"] >= .5*fps
                      or w.get("speaker") != group[-1].get("speaker")
                      or group[-1]["text"].endswith((".", "!", "?", "…"))):
            yield group
            group = []
        group.append(w)
    yield group


def highlight_end(group, i, settings):
    if settings.get("hold", True) and i+1 < len(group):
        return group[i+1]["start"]
    return group[i]["end"]


def exposures(group, settings, selected, fps):
    """Keep the text visible but unlit during a manually timed pause."""
    for i, word in enumerate(group):
        end = highlight_end(group, i, settings)
        for a, b, factor in poses(word["start"], end, fps, i in selected and settings["pop"]):
            yield i, a, b, factor
        if i+1 < len(group) and end < group[i+1]["start"]:
            yield None, end, group[i+1]["start"], 1


def plates(group, style, font_path, width, height, selected=(), fps=30):
    words = [w["text"].upper() if style["uppercase"] else w["text"] for w in group]
    # Keep the whole phrase stationary as its active word changes.
    size = max(6, round(min(width, height)*style["size"]))
    while size >= 5:
        font = ImageFont.truetype(str(font_path), size)
        stroke = max(1, round(size*.075))
        gap = font.getlength(" ")
        # Reserve the peak width before wrapping so neighbours never move.
        accent_size = round(size*style["emphasis_size"]) if selected else size
        peak = round(accent_size*1.1) if selected and style["pop"] else accent_size
        large = ImageFont.truetype(str(font_path), peak) if selected else font
        fonts = [large if i in selected else font for i in range(len(words))]
        widths = [f.getlength(w) for f, w in zip(fonts, words)]
        def length(indices):
            return sum(widths[i] for i in indices) + gap*(len(indices)-1)

        rows = [range(len(words))]
        if len(words) > 1 and length(rows[0])+2*stroke > width*.90:
            split = min(range(1, len(words)), key=lambda k: max(length(range(k)), length(range(k,len(words)))))
            rows = [range(split), range(split,len(words))]
        boxes = [f.getbbox(w, stroke_width=stroke, anchor="ls") for f,w in zip(fonts,words)]
        top, bottom = min(b[1] for b in boxes), max(b[3] for b in boxes)
        step = max(round(size*1.16), bottom-top+2)
        band = bottom-top+4+step*(len(rows)-1)
        if max(map(length, rows))+2*stroke <= width*.90 and band <= height*2*min(style["y"], 1-style["y"]):
            break
        size -= max(1, size//14)
    else:
        raise ValueError("Shorten the caption or decrease the group size")
    for active, a, b, factor in exposures(group, style, selected, fps):
        image = Image.new("RGBA", (width, band))
        draw = ImageDraw.Draw(image)
        for row, indices in enumerate(rows):
            x = (width-length(indices))/2
            for i in indices:
                face = font
                fill = style["highlight"] if i == active else style["color"]
                if i in selected:
                    scale = factor if i == active else 1
                    face = ImageFont.truetype(str(font_path), round(accent_size*scale))
                    if i == active:
                        fill = style["emphasis_color"]
                offset = (widths[i]-face.getlength(words[i]))/2
                draw.text((x+offset, 2-top+step*row), words[i], font=face, anchor="ls", fill=fill,
                          stroke_width=stroke, stroke_fill=style["stroke"])
                x += widths[i]+gap
        yield image, a, b


def save(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def build(project, raw_words, out, settings=None, source=None, font=None, replace=False):
    project = project.expanduser().resolve(strict=True)
    data = json.loads(project.read_text(encoding="utf-8"))
    return compose(data, project.parent, raw_words, out, settings, source, font, replace)


def compose(data, root, raw_words, out, settings=None, source=None, font=None, replace=False,
            *, preserve_text=False, track=None):
    """Build from an in-memory edit without changing the source project."""
    settings = style(settings or {})
    out = out.expanduser()
    if out.is_symlink():
        raise ValueError("Choose a new directory without a symlink")
    out = out.resolve()
    if out.exists():
        raise FileExistsError(f"Use a new folder: {out}")
    font = font or next((p for p in FONTS if Path(p).is_file()), None)
    if not font:
        raise ValueError("Supply --font with a local TrueType font")
    retained = [dict(c) for c in data["clips"] if not c.get("karaoke")
                and (preserve_text or not c.get("caption"))]
    if len(retained) < len(data["clips"]) and not replace:
        raise ValueError("Existing subtitles. Use --replace-captions to replace them in the copy.")
    data = dict(data, clips=retained)
    validated = validate(data, root)
    clips, fps = validated["clips"], validated["fps"]
    limit = max(round(c["at"]*fps)+round(c["duration"]*fps) for c in clips)
    words = on_timeline(read_words(raw_words), bus(validated)["clips"], source)
    for original, normalized in zip(retained, clips):
        if normalized.get("path"):
            original["path"] = os.path.relpath(normalized["path"], out)
    if track is None:
        track = min(31, max(c["track"] for c in clips)+1)
    integer(track, 0, 31, "caption track")
    ids = {c["id"] for c in clips}
    cues = []
    # Keep corrections with this exact timeline for save, undo and version restore.
    data["karaokeEdit"] = dict(words=words, style=settings)
    manual = any(w.get("accent") for w in words)
    if manual and settings["emphasis_color"].lower() in (settings["highlight"].lower(), settings["color"].lower()):
        raise ValueError("Choose a distinct emphasis color")
    use_accents = settings["emphasis"] or bool(settings["keywords"]) or manual
    counts = vocabulary(words) if use_accents else None
    emphasis = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        folder = Path(temp)/"captions"
        (folder/"plates").mkdir(parents=True)
        index = 0
        for group in phrases(words, fps, limit, settings["group"]):
            start = srt_stamp(round(group[0]["start"]*1000/fps))
            end = srt_stamp(round(group[-1]["end"]*1000/fps))
            phrase = " ".join(w["text"] for w in group)
            cues.append(f"{len(cues)+1}\n{start} --> {end}\n{phrase}\n")
            selected = accents(group, settings, counts, fps) if use_accents else {}
            for i, word in enumerate(group):
                if word.get("accent"):
                    selected[i] = "manual"
            for i, method in sorted(selected.items()):
                stop = highlight_end(group, i, settings)
                emphasis.append(dict(text=group[i]["text"], start=group[i]["start"]/fps,
                                     end=stop/fps, method=method))
            for image, a, b in plates(group, settings, font, validated["width"],
                                      validated["height"], selected, fps):
                while f"karaoke-{index}" in ids:
                    index += 1
                name = f"plates/{index:05}.png"
                image.save(folder/name, compress_level=2)
                retained.append(dict(id=f"karaoke-{index}", track=track, kind="image", path=name,
                                     at=a/fps, duration=(b-a)/fps, y=settings["y"], fit="contain",
                                     karaoke=True))
                index += 1
        if use_accents:
            save(folder/"emphasis.json", emphasis)
        save(folder/"words.json", words)
        save(folder/"style.json", settings)
        save(folder/"project.json", data)
        (folder/"captions.srt").write_text("\n".join(cues), encoding="utf-8")
        folder.rename(out)
    return out/"project.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("words", type=Path, help="Timed word JSON")
    parser.add_argument("--out", "-o", type=Path, required=True)
    parser.add_argument("--source", type=Path, help="Map original timestamps through cuts and constant speeds")
    parser.add_argument("--style", type=Path, help="Style JSON file")
    parser.add_argument("--font", type=Path)
    parser.add_argument("--group", type=int, help="Words per phrase, 1–8")
    parser.add_argument("--highlight", help="Active word color, #RRGGBB")
    parser.add_argument("--emphasis", action=argparse.BooleanOptionalAction,
                        help="Automatically choose a key word in each phrase")
    parser.add_argument("--keyword", dest="keywords", action="append", help="Emphasise this term. Repeatable")
    parser.add_argument("--emphasis-color", help="Active key word color, #RRGGBB")
    parser.add_argument("--emphasis-size", type=float, help="Key word size multiplier, 1.05–1.6")
    parser.add_argument("--pop", action=argparse.BooleanOptionalAction, help="Animate key words on their beat")
    parser.add_argument("--hold", action=argparse.BooleanOptionalAction,
                        help="Hold the active color until the next word in the phrase")
    parser.add_argument("--replace-captions", action="store_true")
    args = parser.parse_args()
    try:
        settings = style(json.loads(args.style.read_text(encoding="utf-8")) if args.style else {})
        for key in ("group", "highlight", "emphasis", "keywords", "emphasis_color", "emphasis_size", "pop", "hold"):
            if getattr(args, key) is not None:
                settings[key] = getattr(args, key)
        print(build(args.project, json.loads(args.words.read_text(encoding="utf-8")), args.out,
                    settings, args.source, args.font, args.replace_captions))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
