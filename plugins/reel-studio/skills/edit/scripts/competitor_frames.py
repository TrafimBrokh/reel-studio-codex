"""Timestamped local opening and full-clip stills for human comparison."""
from contextlib import ExitStack
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

from animate import FONTS


_LIMIT = 36_000


def _validate(clip, out, stem):
    if (not isinstance(stem, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", stem)
            or clip.is_symlink() or not clip.is_file() or out.is_symlink() or not out.is_dir()):
        raise ValueError


def _sample(clip, folder, *, full=False):
    source = ["-v", "error", "-threads", "2", "-protocol_whitelist", "file",
              "-format_whitelist", "mov,matroska,webm", "-i", str(clip.resolve())]
    # Read in presentation order, including reordered packets past the opening.
    # Probe one extra frame so a long clip cannot silently lose its ending.
    interval = f"%+#{_LIMIT + 1}" if full else "%+4"
    timeout = 60 if full else 15
    probe = subprocess.run([
        "ffprobe", *source, "-select_streams", "V:0", "-read_intervals", interval,
        "-show_entries", "frame=best_effort_timestamp_time,duration_time,pkt_duration_time:"
                         "frame_side_data=:stream=duration", "-of", "json",
    ], capture_output=True, check=True, timeout=timeout)
    if probe.stderr:
        raise ValueError
    data = json.loads(probe.stdout)
    records = data.get("frames", [])
    pts = [float(row["best_effort_timestamp_time"]) for row in records]
    times = [round(t - pts[0], 6) for t in pts]
    if (not times or len(times) > _LIMIT or not math.isfinite(times[-1])
            or not all(a < b for a, b in zip(times, times[1:]))):
        raise ValueError
    duration = None
    if full:
        # Container duration can include a longer audio track. Matroska often
        # supplies only per-frame durations, named pkt_duration on older FFmpeg.
        last = records[-1]
        tail = float(last.get("duration_time", last.get("pkt_duration_time", 0)))
        duration = float(data["streams"][0].get("duration", 0))
        if duration <= times[-1]:
            duration = round(times[-1] + tail, 6)
        if not math.isfinite(duration) or duration <= times[-1]:
            raise ValueError
    else:
        times = [t for t in times if t < 3]
    count = min(9 if full else 4, len(times))
    indices = [0]
    for i in range(1, count):
        target = times[-1] * i / (count - 1)
        candidates = range(indices[-1] + 1, len(times) - count + i + 1)
        indices.append(min(candidates, key=lambda n: abs(times[n] - target)))
    select = "+".join(f"eq(n,{n})" for n in indices)
    size = "'min(iw,960)':'min(ih,1280)'" if full else "400:560"
    subprocess.run([
        "ffmpeg", "-nostdin", "-n", "-xerror", "-filter_threads", "1", *source,
        "-map", "0:V:0", "-an", "-map_metadata", "-1", "-vsync", "0",
        "-vf", f"select='{select}',scale={size}:force_original_aspect_ratio=decrease",
        "-frames:v", str(len(indices)), "-threads", "1", "%d.png",
    ], cwd=folder, check=True, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return [times[i] for i in indices], duration


def _sheet(folder, times, columns=4):
    face = next((f for f in FONTS if Path(f).is_file()), None)
    font = ImageFont.truetype(face, 20) if face else ImageFont.load_default()
    with Image.open(folder / "1.png") as first:
        first.thumbnail((400, 560))
        w, h = max(190, first.width), first.height
    columns = min(columns, len(times))
    rows = math.ceil(len(times) / columns)
    sheet = Image.new("RGB", ((w + 12) * columns + 12, (h + 50) * rows + 12), "#10171e")
    draw = ImageDraw.Draw(sheet)
    for i, t in enumerate(times):
        x, y = 12 + (i % columns) * (w + 12), 12 + (i // columns) * (h + 50)
        with Image.open(folder / f"{i + 1}.png") as frame:
            frame.thumbnail((w, h))
            sheet.paste(frame, (x + (w - frame.width) // 2, y))
        draw.text((x, y + h + 12), f"{i + 1:02}    {t:.3f} s", font=font, fill="#72eac3")
    return sheet


def frames(clip, out_dir, stem):
    """Return a relative sheet name or an explicit gap in the report."""
    try:
        clip, out_dir = Path(clip), Path(out_dir)
        _validate(clip, out_dir, stem)
        target = out_dir / (stem + ".jpg")
        with tempfile.TemporaryDirectory(dir=out_dir) as work:
            folder = Path(work)
            times, _ = _sample(clip, folder)
            sheet = _sheet(folder, times)
            with target.open("xb") as stream:
                sheet.save(stream, format="JPEG", quality=92, subsampling=0)
        return {"sheet": target.name, "times": times,
                "note": "Seconds from the first frame. Compare the opening image and on-screen text."}
    except FileExistsError:
        note = "Existing frame sheet left unchanged."
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        note = "Opening frames unavailable. Check the local video and FFmpeg."
    return {"sheet": None, "times": [], "note": note}


def timeline(clip, out, stem):
    """Sample nine positions from first to last frame, in seconds from the first."""
    try:
        clip, out = Path(clip), Path(out)
        _validate(clip, out, stem)
        dest = out / (stem + "-timeline")
        # Reserve a private destination and roll back only files created here.
        with ExitStack() as rollback, tempfile.TemporaryDirectory(dir=out) as work:
            dest.mkdir(mode=0o700)
            rollback.callback(dest.rmdir)

            def save(image, name):
                path = dest / name
                with path.open("xb") as stream:
                    rollback.callback(path.unlink)
                    image.convert("RGB").save(stream, format="JPEG", quality=92, subsampling=0)
                return path.relative_to(out).as_posix()

            folder = Path(work)
            times, duration = _sample(clip, folder, full=True)
            sheet = save(_sheet(folder, times, columns=3), "sheet.jpg")
            samples = []
            for i, t in enumerate(times, 1):
                with Image.open(folder / f"{i}.png") as frame:
                    samples.append({"time": t, "file": save(frame, f"{i:02}.jpg")})
            rollback.pop_all()
        note = "Fewer than six frames available. Showing every frame." if len(samples) < 6 else None
        return {"sheet": sheet, "note": note, "samples": samples, "duration": duration}
    except FileExistsError:
        note = "Existing timeline left unchanged."
    except (OSError, ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError):
        note = "Timeline unavailable. Check the local video, FFmpeg and the 36,000-frame limit."
    return {"sheet": None, "note": note, "samples": [], "duration": None}
