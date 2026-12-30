"""Sample normalized, silent footage for local search and manual review."""
import math
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageStat

from describe import color
from footage_records import checked_directory
from footage_video import inspect_video
import scenes

MAX_FRAMES = 12


def _windows(path, info):
    """Keep actual cuts for short clips. Avoid decoding long recordings in full."""
    length = info["duration"]
    if length > 120:
        step = (length - 3) / (MAX_FRAMES - 1)
        return [(round(i * step, 6), min(length, round(i * step + 3, 6)))
                for i in range(MAX_FRAMES)]
    # scenes.cuts scales to a fixed width. Skip that pass for unusually tall frames.
    changes = scenes.cuts(path, {"index": 0}, 7) if info["height"] <= 4 * info["width"] else []
    parts = list(scenes.intervals(length, changes, 3))
    if len(parts) > MAX_FRAMES:
        parts = [parts[round(i * (len(parts) - 1) / (MAX_FRAMES - 1))]
                 for i in range(MAX_FRAMES)]
    return [(start, min(end, length)) for start, end in parts]


def _clean(text, size):
    text = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(text.split())[:size].rstrip()


def _sample(path, start, end, frame):
    """A sparse recording can have no new frame in a window. Never borrow the next shot."""
    for at in ((start + end) / 2, start):
        filters = (f"settb=AVTB,trim=end={end-at:.6f},"
                   "scale='min(1200,iw)':'min(1200,ih)':force_original_aspect_ratio=decrease")
        try:
            data = subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-ss", f"{at:.6f}", "-threads", "1",
                "-protocol_whitelist", "file", "-f", "mov", "-i", str(path),
                "-an", "-vf", filters, "-frames:v", "1", "-threads", "1",
                "-c:v", "png", "-f", "image2pipe", "pipe:1",
            ], capture_output=True, timeout=15, check=True).stdout
        except subprocess.SubprocessError:
            raise ValueError("Could not sample normalized video") from None
        if data:
            frame.write_bytes(data)
            return True
    return False


def _review(frames, windows, info, rows, preview):
    w, h = info["width"], info["height"]
    shape = "vertical" if h > w else "horizontal" if w > h else "square"
    labels = [shape, f"{w}x{h}", "silent"]
    moments = []
    width, height = (216, 320) if h > w else (320, 216)
    columns = min(4 if h > w else 3, len(frames))
    sheet = Image.new("RGB", (columns * width, math.ceil(len(frames) / columns) * (height + 28)),
                      "#14181f")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=15)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()

    for i, (frame, (start, end), row) in enumerate(zip(frames, windows, rows)):
        x, y = (i % columns) * width, (i // columns) * (height + 28)
        with Image.open(frame) as source:
            sample = source.convert("RGB")
            small = sample.resize((48, 36))
            light = ImageStat.Stat(small.convert("L")).mean[0]
            tone = "dark" if light < 80 else "bright" if light > 170 else "mid-tone"
            sample.thumbnail((width - 12, height - 12))
            sheet.paste(sample, (x + (width - sample.width) // 2, y + (height - sample.height) // 2))
        draw.text((x + 8, y + height), f"{i + 1:02d}    {start:.2f} - {end:.2f} s", "#ddedff", font=font)
        terms = [tone, color(small)]
        terms.extend(_clean(label.casefold(), 100) for label in row.get("labels", ()))
        terms = list(dict.fromkeys(t for t in terms if t))
        text = _clean(row.get("ocr", ""), 250)
        if text:
            terms.append("on-screen text")
        labels.extend(terms)
        label = ", ".join(terms)[:235].rstrip()
        if text:
            label += " | OCR “" + text + "”"
        moments.append(dict(start=start, end=end, label=label))
    sheet.save(preview, format="JPEG", quality=90)
    return {"labels": list(dict.fromkeys(labels))[:100], "moments": moments}


def describe(path: Path, *, vision: bool, sheet: Path) -> dict:
    """Index representative frames, not every shot. OCR and labels are untrusted hints."""
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != ".mp4":
        raise ValueError("Choose a normalized silent MP4")
    if sheet.is_symlink() or sheet.exists() or sheet.suffix.lower() not in {".jpg", ".jpeg"}:
        raise ValueError("Choose a fresh JPEG path")
    path = path.absolute()
    info = inspect_video(path)
    if info["codec"] != "h264":
        raise ValueError("Choose a normalized silent MP4")

    sheet = checked_directory(sheet.parent, create=True) / sheet.name
    with tempfile.TemporaryDirectory(dir=sheet.parent) as tmp:
        frames, windows = [], []
        for i, (start, end) in enumerate(_windows(path, info)):
            frame = Path(tmp) / f"{i}.png"
            if _sample(path, start, end, frame):
                frames.append(frame)
                windows.append((start, end))
        if not frames:
            raise ValueError("No visible frames in sampled windows")
        rows = scenes.vision(frames) if vision else [{} for _ in frames]
        preview = Path(tmp) / "sheet.jpg"
        result = _review(frames, windows, info, rows, preview)
        preview.chmod(0o600)
        os.link(preview, sheet)
        return result
