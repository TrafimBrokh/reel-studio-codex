"""Frame-aligned SRT editing and transparent title cards for FFmpeg builds without libass."""
import re
from pathlib import Path

FPS = 30
STAMP = r"(\d+):([0-5]\d):([0-5]\d)[,.](\d{3})"


def timecode(ticks, fps=FPS):
    ms = round(1000 * ticks / fps)
    sec, ms = divmod(ms, 1000)
    minutes, sec = divmod(sec, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{sec:02},{ms:03}"


def to_frame(stamp, fps=FPS):
    h, m, s, ms = map(int, stamp)
    return round((3600*h + 60*m + s + ms/1000) * fps)


def read_srt(path, fps=FPS):
    raw = Path(path).read_text(encoding="utf-8-sig").strip()
    for block in re.split(r"\n[ \t]*\n+", raw):
        lines = block.splitlines()
        if lines and lines[0].strip().isdigit():
            lines.pop(0)
        match = re.fullmatch(STAMP + r"\s*-->\s*" + STAMP, lines[0].strip()) if lines else None
        if not match or len(lines) < 2:
            raise ValueError(f"Invalid SRT cue in {path}: {block[:70]}")
        start, end = to_frame(match.groups()[:4], fps), to_frame(match.groups()[4:], fps)
        if end <= start:
            raise ValueError("A subtitle must last at least one frame")
        yield start, end, " ".join(" ".join(lines[1:]).split())


def remap(cues, spans):
    """Intersect source cues with retained spans. Join a cue crossing a removed gap."""
    def position(t):
        return sum(max(0, min(stop, t) - start) for start, stop in spans)
    events = []
    for a, b, text in cues:
        start, stop = position(a), position(b)
        if stop <= start:
            continue
        if events and events[-1][1] > start:
            raise ValueError("Overlapping or unordered captions. Edit the source SRT first.")
        events.append((start, stop, text))
    if not events:
        raise ValueError("No subtitles in the retained footage. Check source vs export timing.")
    return events


def write_srt(events, path, fps=FPS):
    with path.open("x", encoding="utf-8") as file:
        for i, (start, stop, text) in enumerate(events, 1):
            file.write(f"{i}\n{timecode(start, fps)} --> {timecode(stop, fps)}\n{text}\n\n")


def plate(text, width, height, output, font_path=None, cover=False):
    from PIL import Image, ImageDraw, ImageFont
    from animate import FONTS

    font_path = font_path or next((p for p in FONTS if Path(p).is_file()), None)
    if not font_path:
        raise ValueError("Supply --font with a bold .ttf file")
    base = round(min(width*.071, height*.085) * (1.43 if cover else 1))
    canvas = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(canvas)
    if text:
        for size in range(base, max(4, round(base*.55))-1, -1):
            font = ImageFont.truetype(str(font_path), size)
            lines = [""]
            for word in text.split():
                proposed = f"{lines[-1]} {word}".strip()
                if lines[-1] and font.getlength(proposed) > width*.81:
                    lines.append(word)
                else:
                    lines[-1] = proposed
            if len(lines) <= 2 and max(map(font.getlength, lines)) <= width*.81:
                break
        else:
            raise ValueError(f"Shorten or split this subtitle: {text[:50]}")
        stroke = max(1, round(size*.075))
        gap = round(size*1.12)
        for i, line in enumerate(lines):
            x = width//2
            y = int(height*(.33 if cover else .70) + (i-(len(lines)-1)/2)*gap)
            draw.text((x, y+stroke), line, font=font, anchor="mm", fill="#000000AC",
                      stroke_width=stroke+1, stroke_fill="#00000080")
            draw.text((x, y), line, font=font, anchor="mm", fill="white",
                      stroke_width=stroke, stroke_fill="#101118")
    canvas.save(output, compress_level=1)


def track(events, width, height, length, work, font):
    """Only store one PNG per cue. The generated list contains no user filenames."""
    plate("", width, height, work/"blank.png", font)
    with (work/"text.ffconcat").open("x", encoding="utf-8") as file:
        file.write("ffconcat version 1.0\n")

        def emit(name, count):
            if count > 0:
                file.write(f"file {name}.png\noption framerate {FPS}\nduration {count/FPS:.9f}\n")
        last = 0
        for i, (start, end, text) in enumerate(events):
            emit("blank", start-last)
            plate(text, width, height, work/f"{i}.png", font)
            emit(i, end-start)
            last = end
        emit("blank", length-last)
        file.write(f"file blank.png\noption framerate {FPS}\n")
    return work/"text.ffconcat"
