"""Place word-highlighted phrase overlays on a copy of a Reel Studio project."""
import argparse
import json
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from animate import FONTS
from project import color, integer, number, string, validate
from transcribe import srt_stamp

DEFAULT = dict(color="#FFFFFF", highlight="#7BFFCC", stroke="#11141C",
               size=.075, y=.71, group=4, uppercase=False)


def style(values):
    if not isinstance(values, dict) or set(values) - DEFAULT.keys():
        raise ValueError(f"Expected style fields from {list(DEFAULT)}")
    s = {**DEFAULT, **values}
    for key in ("color", "highlight", "stroke"):
        color(s[key])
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
        start = number(item["start"], 0, 86400, "start")
        end = number(item["end"], start, 86400, "end")
        text = string(item["text"], 256, "text")
        if words and start < words[-1]["start"]:
            raise ValueError("Sort words by start time")
        words.append(dict(item, text=" ".join(text.split())))
    return words


def on_timeline(words, clips, source):
    """Keep words intersecting audible spans, joining both sides of a split."""
    if source is None:
        return words
    source = str(source.expanduser().resolve(strict=True))
    spans = [c for c in clips if c.get("path") == source
             and c["kind"] in ("video", "audio") and c["volume"]]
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
        start = round(word["start"]*fps)
        if start >= limit:
            if word["start"] > limit/fps + .001:
                raise ValueError("Words extend beyond project. Check --source and the selected audio.")
            start = limit - 1
        end = min(limit, max(start+1, round(word["end"]*fps)))
        if items and items[-1]["start"] == start:
            items[-1]["text"] += " " + word["text"]
            items[-1]["end"] = max(items[-1]["end"], end)
            continue
        if items:
            items[-1]["end"] = min(items[-1]["end"], start)
        items.append(dict(word, start=start, end=end))
    if not items:
        raise ValueError("No matching words in audible clips")
    group = []
    for w in items:
        if group and (len(group) >= count or w["start"]-group[-1]["end"] >= .5*fps
                      or w.get("speaker") != group[-1].get("speaker")
                      or group[-1]["text"].endswith((".", "!", "?", "…"))):
            yield group
            group = []
        group.append(w)
    yield group


def plates(group, style, font_path, width, height):
    words = [w["text"].upper() if style["uppercase"] else w["text"] for w in group]
    # Keep the whole phrase stationary as its active word changes.
    size = max(6, round(min(width, height)*style["size"]))
    while size >= 5:
        font = ImageFont.truetype(str(font_path), size)
        stroke = max(1, round(size*.075))
        gap = font.getlength(" ")
        widths = [font.getlength(w) for w in words]
        def length(indices):
            return sum(widths[i] for i in indices) + gap*(len(indices)-1)

        rows = [range(len(words))]
        if len(words) > 1 and length(rows[0])+2*stroke > width*.90:
            split = min(range(1, len(words)), key=lambda k: max(length(range(k)), length(range(k,len(words)))))
            rows = [range(split), range(split,len(words))]
        boxes = [font.getbbox(w, stroke_width=stroke, anchor="ls") for w in words]
        top, bottom = min(b[1] for b in boxes), max(b[3] for b in boxes)
        step = max(round(size*1.16), bottom-top+2)
        band = bottom-top+4+step*(len(rows)-1)
        if max(map(length, rows))+2*stroke <= width*.90 and band <= height*2*min(style["y"], 1-style["y"]):
            break
        size -= max(1, size//14)
    else:
        raise ValueError("Shorten the caption or decrease the group size")
    for active, word in enumerate(group):
        image = Image.new("RGBA", (width, band))
        draw = ImageDraw.Draw(image)
        for row, indices in enumerate(rows):
            x = (width-length(indices))/2
            for i in indices:
                fill = style["highlight"] if i == active else style["color"]
                draw.text((x, 2-top+step*row), words[i], font=font, anchor="ls", fill=fill,
                          stroke_width=stroke, stroke_fill=style["stroke"])
                x += widths[i]+gap
        end = group[active+1]["start"] if active+1 < len(group) else word["end"]
        yield image, word["start"], end


def save(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def build(project, raw_words, out, settings=None, source=None, font=None, replace=False):
    settings = style(settings or {})
    project = project.expanduser().resolve(strict=True)
    out = out.expanduser()
    if out.is_symlink():
        raise ValueError("Choose a new directory without a symlink")
    out = out.resolve()
    if out.exists():
        raise FileExistsError(f"Use a new folder: {out}")
    font = font or next((p for p in FONTS if Path(p).is_file()), None)
    if not font:
        raise ValueError("Supply --font with a local TrueType font")
    data = json.loads(project.read_text(encoding="utf-8"))
    retained = [c for c in data["clips"] if not c.get("caption") and not c.get("karaoke")]
    if len(retained) < len(data["clips"]) and not replace:
        raise ValueError("Existing subtitles. Use --replace-captions to replace them in the copy.")
    data["clips"] = retained
    validated = validate(data, project.parent)
    clips, fps = validated["clips"], validated["fps"]
    limit = max(round(c["at"]*fps)+round(c["duration"]*fps) for c in clips)
    words = on_timeline(read_words(raw_words), clips, source)
    for original, normalized in zip(retained, clips):
        if normalized.get("path"):
            original["path"] = os.path.relpath(normalized["path"], out)
    track = min(31, max(c["track"] for c in clips)+1)
    ids = {c["id"] for c in clips}
    cues = []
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
            for image, a, b in plates(group, settings, font, validated["width"], validated["height"]):
                while f"karaoke-{index}" in ids:
                    index += 1
                name = f"plates/{index:05}.png"
                image.save(folder/name, compress_level=2)
                retained.append(dict(id=f"karaoke-{index}", track=track, kind="image", path=name,
                                     at=a/fps, duration=(b-a)/fps, y=settings["y"], fit="contain",
                                     karaoke=True))
                index += 1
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
    parser.add_argument("--replace-captions", action="store_true")
    args = parser.parse_args()
    try:
        settings = style(json.loads(args.style.read_text(encoding="utf-8")) if args.style else {})
        for key in ("group", "highlight"):
            if getattr(args, key) is not None:
                settings[key] = getattr(args, key)
        print(build(args.project, json.loads(args.words.read_text(encoding="utf-8")), args.out,
                    settings, args.source, args.font, args.replace_captions))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
