"""One-line timed captions with editable opening and reviewed payoff text."""
import argparse
from pathlib import Path

from PIL import ImageFont

from animate import FONTS
from caption_emphasis import accents, vocabulary
from captions import write_srt
from compositor import _text
from karaoke import highlight_end, on_timeline, phrases, plates, read_words, save, style
from project import frames, media_info, number, string, validate
from reel import local
from short_groups import group_words
from short_project import free_track, project_copy, read_json
from tracks import bus


def _groups(words, fps, limit):
    """Use the same frame quantization as karaoke, then balance phrases in seconds."""
    if any(len(w["text"].split()) != 1 for w in words):
        raise ValueError("Provide one timed word per entry")
    if any(w["start"] > limit/fps + 1e-6 or w["end"] > limit/fps + 1e-6 for w in words):
        raise ValueError("Use words timed to this edit or map them with --source")
    timed = []
    previous_multiple = False
    for (word,) in phrases(words, fps, limit, 1):
        # Words sharing a frame have one simultaneous highlight, never synthetic timing.
        count = len(word["text"].split())
        if count > 3:
            raise ValueError("More than three words share a frame. Check the word timing")
        if count > 1 or previous_multiple:
            word["breakBefore"] = True
        previous_multiple = count > 1
        timed.append(dict(word, start=word["start"]/fps, end=word["end"]/fps))
    for group in group_words(timed):
        yield [dict(w, start=round(w["start"]*fps), end=round(w["end"]*fps)) for w in group]


def _region(value, fps, duration):
    if not isinstance(value, dict):
        raise ValueError("Cards and payoff must be objects with start and end")
    start = frames(number(value.get("start"), 0, duration, "start"), fps)
    end = frames(number(value.get("end"), 0, duration, "end"), fps)
    if start >= end:
        raise ValueError("Each interval needs at least one frame")
    return start, end


def _title(name, text, span, track, size, face_top=None):
    """Fit native editable text using the same display bounds as the compositor."""
    width, height = size
    text = " ".join(string(text, 100, name).split())
    start, end = span
    clip = dict(id=name, track=track, kind="text", at=start, duration=end-start,
                text=text, x=.475, y=.68, color="#FFFFFF")
    room = .22 if face_top is None else min(.20, face_top - .135)
    unit = min(size)
    px = max(6, round(unit*.085))
    while px >= max(5, round(unit*.032)):
        clip["fontSize"] = px
        _, _, (w, h) = _text(clip, width)
        if w <= width*.80 and h <= min(height*room, 2.8*px + 3):
            if face_top is not None:
                clip["y"] = .10 + room/2
            return clip
        px -= max(1, px//12)
    raise ValueError(f"Shorten {name} or leave more room above the face")


def _layout(data, track, duration, hook, hook_duration, face_top, cards, payoff):
    fps = data["fps"]
    size = data["width"], data["height"]
    titles, regions = [], []
    if hook is not None:
        number(face_top, .14, .9, "face top")
        stop = frames(min(duration, number(hook_duration, 1/fps, 86400, "hook duration")), fps)
        titles.append(_title("short-hook", hook, (0, stop), track, size, face_top))
        regions.append((0, stop, "hook", None))
    if payoff is not None:
        if not isinstance(payoff, dict) or payoff.get("reviewed") is not True:
            raise ValueError("Supply the editor's approved text with reviewed set to true")
        a, b = _region(payoff, fps, duration)
        titles.append(_title("short-payoff", payoff.get("text"), (a, b), track, size))
        regions.append((a, b, "payoff", None))
    if cards is not None:
        if not isinstance(cards, list) or len(cards) > 500:
            raise ValueError("Provide a list of up to 500 card intervals")
        for card in cards:
            a, b = _region(card, fps, duration)
            y = number(card["y"], .18, .60, "card y") if "y" in card else None
            regions.append((a, b, "raised" if y else "card", y))
    regions.sort()
    if any(left[1] > right[0] for left, right in zip(regions, regions[1:])):
        raise ValueError("Keep the hook, cards and payoff in separate intervals")
    return titles, regions


def _one_line(group, settings, font_path, width, height, selected):
    """Reserve each emphasis width before karaoke.plates can wrap to two lines."""
    unit = min(width, height)
    px = max(6, round(unit*settings["size"]))
    while px >= max(6, round(unit*.028)):
        base = ImageFont.truetype(str(font_path), px)
        accent = ImageFont.truetype(str(font_path), round(px*settings["emphasis_size"]))
        line = base.getlength(" ")*(len(group)-1) + 2*max(1, round(px*.075))
        line += sum((accent if i in selected else base).getlength(w["text"])
                    for i, w in enumerate(group))
        if line <= width*.78:
            return dict(settings, size=px/unit)
        px -= max(1, px//12)
    raise ValueError("Add a phrase break before a long word or check the font")


def _draw(words, data, stage, track, regions, font):
    width, height, fps = data["width"], data["height"], data["fps"]
    settings = style(dict(group=3, emphasis=True, pop=False, emphasis_size=1.12, y=.71))
    font = local(font) if font else next((p for p in FONTS if Path(p).is_file()), None)
    if not font:
        raise ValueError("Provide a local TrueType font with --font")
    (stage / "plates").mkdir()
    clips, audit, cues = [], [], []
    counts = vocabulary(words)
    limit = round(max(c["at"] + c["duration"] for c in data["clips"])*fps)
    for group in _groups(words, fps, limit):
        a, b = group[0]["start"], group[-1]["end"]
        text = " ".join(w["text"] for w in group)
        cues.append((a, b, text))
        overlaps = {(mode, y) for start, end, mode, y in regions
                    if start < b/fps and a/fps < end}
        if ("hook", None) in overlaps and any(mode == "raised" for mode, _ in overlaps):
            raise ValueError("Use breakBefore to keep raised captions clear of the opening title")
        overlaps.discard(("hook", None))
        if len(overlaps) > 1:
            raise ValueError("Split the phrase across different graphic regions with breakBefore")
        mode, y = next(iter(overlaps), ("caption", settings["y"]))
        row = dict(start=a/fps, end=b/fps, text=text, display=mode)
        audit.append(row)
        if mode in ("card", "payoff"):
            continue
        selected = {i: "manual" for i, w in enumerate(group) if w.get("accent")}
        selected = selected or accents(group, settings, counts, fps)
        chosen = _one_line(group, dict(settings, y=y), font, width, height, selected)
        row.update(y=y, fontSize=round(chosen["size"]*min(width, height)),
                   emphasis=[dict(text=group[i]["text"], start=group[i]["start"]/fps,
                                  end=highlight_end(group, i, chosen)/fps, method=how)
                             for i, how in selected.items()])
        for image, start, end in plates(group, chosen, font, width, height, selected, fps):
            name = f"plates/{len(clips):05}.png"
            image.save(stage / name, compress_level=2)
            clips.append(dict(id=f"short-word-{len(clips)}", track=track, kind="image", path=name,
                              at=start/fps, duration=(end-start)/fps, x=.475, y=y, fit="contain",
                              karaoke=True))
    write_srt(cues, stage / "captions.srt", fps)
    save(stage / "words.json", words)
    save(stage / "style.json", settings)
    return clips, audit, settings


def build(project, raw_words, out, *, source=None, hook=None, hook_duration=2.0, face_top=.30,
          cards=None, payoff=None, replace=False, font=None):
    """Publish a new, layered project and a separate spoken-word SRT on the final clock."""
    with project_copy(project, out) as (raw, _, stage):
        retained = [c for c in raw["clips"]
                    if not (c["kind"] == "text" and c.get("caption") is True
                            or c["kind"] == "image" and c.get("karaoke") is True)]
        if len(retained) < len(raw["clips"]) and not replace:
            raise ValueError("Use --replace-captions to replace existing subtitles in the copy")
        raw["clips"] = retained
        data = validate(raw, stage)
        fps = data["fps"]
        duration = round(max(c["at"] + c["duration"] for c in data["clips"])*fps) / fps
        above = max((c["track"] for c in retained if c["kind"] != "audio"), default=-1)
        track = free_track(data, above)
        titles, regions = _layout(data, track, duration, hook, hook_duration, face_top, cards, payoff)
        if source is not None and not media_info(source)["audio"]:
            raise ValueError("Choose a source with recorded speech")
        words = on_timeline(read_words(raw_words), bus(data)["clips"], source)
        layers, audit, settings = _draw(words, data, stage, track, regions, font)
        raw["clips"].extend(titles + layers)
        raw["karaokeEdit"] = dict(words=words, style=settings)
        validate(raw, stage)
        save(stage / "short-captions.json", dict(groups=audit, track=track, titles=titles,
                                                cards=cards or [], payoff=payoff,
                                                faceTop=face_top if hook else None))
    return Path(out).expanduser().resolve() / "project.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("raw_words", metavar="WORDS", type=Path, help="Timed word JSON")
    parser.add_argument("--out", "-o", type=Path, required=True, help="Fresh output directory")
    parser.add_argument("--source", type=Path, help="Map original word times through audible clips")
    parser.add_argument("--hook", help="Opening title above the face")
    parser.add_argument("--hook-duration", type=float, default=2.0)
    parser.add_argument("--face-top", type=float, default=.30, help="Fraction of the frame from the top")
    parser.add_argument("--cards", type=Path, help="JSON intervals {start,end}, optional raised y")
    parser.add_argument("--payoff", type=Path, help="JSON {start,end,text,reviewed:true}")
    parser.add_argument("--replace-captions", action="store_true", dest="replace")
    parser.add_argument("--font", type=Path, help="Local caption font")
    args = parser.parse_args()
    try:
        for name in ("raw_words", "cards", "payoff"):
            if getattr(args, name):
                value = read_json(getattr(args, name))
                if value is None:
                    raise ValueError(f"Invalid {name} file")
                setattr(args, name, value)
        print(build(**vars(args)))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
