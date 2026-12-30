"""Timestamped, local opening stills for human comparison."""
from pathlib import Path
import re
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

from animate import FONTS


def _sample(clip, folder):
    source = ["-v", "error", "-threads", "2", "-protocol_whitelist", "file",
              "-format_whitelist", "mov,matroska,webm", "-i", str(clip.resolve())]
    # Probe past the cutoff for reordered packets, then keep presentation times < 3 s.
    data = subprocess.check_output([
        "ffprobe", *source, "-select_streams", "V:0", "-read_intervals", "%+4",
        "-show_entries", "frame=best_effort_timestamp_time:frame_side_data=", "-of", "csv=p=0",
    ], stderr=subprocess.DEVNULL, timeout=15)
    pts = [float(row.split(b",", 1)[0]) for row in data.splitlines() if row.strip()]
    times = [round(t - pts[0], 6) for t in pts]
    if not times or times[0] != 0 or not all(a < b for a, b in zip(times, times[1:])):
        raise ValueError
    times = [t for t in times if t < 3]
    count = min(4, len(times))
    indices = [0]
    for i in range(1, count):
        target = times[-1] * i / (count - 1)
        candidates = range(indices[-1] + 1, len(times) - count + i + 1)
        indices.append(min(candidates, key=lambda n: abs(times[n] - target)))
    select = "+".join(f"eq(n,{n})" for n in indices)
    subprocess.run([
        "ffmpeg", "-nostdin", "-n", "-xerror", "-filter_threads", "1", *source,
        "-map", "0:V:0", "-an", "-map_metadata", "-1", "-vsync", "0",
        "-vf", f"select='{select}',scale=400:560:force_original_aspect_ratio=decrease",
        "-frames:v", str(len(indices)), "-threads", "1", "%d.png",
    ], cwd=folder, check=True, timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return [times[i] for i in indices]


def _sheet(folder, times):
    face = next((f for f in FONTS if Path(f).is_file()), None)
    font = ImageFont.truetype(face, 20) if face else ImageFont.load_default()
    with Image.open(folder / "1.png") as first:
        w, h = max(190, first.width), first.height
    sheet = Image.new("RGB", ((w + 12) * len(times) + 12, h + 62), "#10171e")
    draw = ImageDraw.Draw(sheet)
    for i, t in enumerate(times):
        x = 12 + i * (w + 12)
        with Image.open(folder / f"{i + 1}.png") as frame:
            sheet.paste(frame, (x + (w - frame.width) // 2, 12))
        draw.text((x, h + 24), f"{i + 1:02}    {t:.3f} s", font=font, fill="#72eac3")
    return sheet


def frames(clip, out_dir, stem):
    """Return a relative sheet name or an explicit gap in the report."""
    try:
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", stem) or not clip
                or clip.is_symlink() or not clip.is_file() or out_dir.is_symlink()):
            raise ValueError
        target = out_dir / (stem + ".jpg")
        with tempfile.TemporaryDirectory(dir=out_dir) as work:
            folder = Path(work)
            times = _sample(clip, folder)
            sheet = _sheet(folder, times)
            with target.open("xb") as stream:
                sheet.save(stream, format="JPEG", quality=92, subsampling=0)
        return {"sheet": target.name, "times": times,
                "note": "Seconds from the first frame. Compare the opening image and on-screen text."}
    except FileExistsError:
        note = "Existing frame sheet left unchanged."
    except (OSError, ValueError, subprocess.SubprocessError):
        note = "Opening frames unavailable. Check the local video and FFmpeg."
    return {"sheet": None, "times": [], "note": note}
