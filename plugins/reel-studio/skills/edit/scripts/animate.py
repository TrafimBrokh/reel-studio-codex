"""Render a silent, portrait metric or title insert from text and vector primitives."""

import argparse
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

SIZE, FPS = (1080, 1920), 30
CX, CY = 540, 800
FONTS = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)


def mix(start, end, amount):
    return tuple(round(a + (b - a) * amount) for a, b in zip(start, end))


def fit(text, font_path, width, max_size, height):
    for size in range(max_size, 35, -2):
        font = ImageFont.truetype(str(font_path), size)
        left, top, right, bottom = font.getbbox(text)
        if right - left <= width and bottom - top <= height:
            return font, ((left + right) // 2, (top + bottom) // 2)
    raise ValueError(f"Shorten this line to fit the safe area: {text!r}")


def ease(t):
    return 1 - (1 - min(1, max(0, t))) ** 3


def ring(layer, color, fraction):
    # Draw at double resolution for a smooth arc with rounded ends.
    draw = ImageDraw.Draw(layer)
    draw.arc((80, 80, 1520, 1520), -90, -90 + 360 * fraction, fill=color, width=36)
    for angle in (0, math.tau * fraction):
        x, y = 800 + 702 * math.sin(angle), 800 - 702 * math.cos(angle)
        draw.ellipse((x - 18, y - 18, x + 18, y + 18), fill=color)


def frames(args):
    bg, accent = args.background, args.accent
    brightness = sum(c * w for c, w in zip(bg, (0.21, 0.72, 0.07)))
    ink = (250, 250, 250) if brightness < 140 else (14, 17, 26)
    meter = args.progress is not None
    width = 548 if meter else 806
    value = fit(args.value, args.font, width, 268, 208)
    label = fit(args.label, args.font, width, 62, 64)

    # Keep the lower third clear for the host video's captions.
    base = Image.new("RGB", SIZE, bg)
    halo = Image.radial_gradient("L").point(lambda x: round(255 * max(0, 1 - x / 177) ** 2))
    base.paste(mix(bg, accent, 0.18), (CX - 900, CY - 900, CX + 900, CY + 900),
               halo.resize((1800, 1800)))
    if meter:
        track = Image.new("RGBA", (1600, 1600))
        ring(track, mix(bg, ink, 0.13), 1)
        ticks = ImageDraw.Draw(track)
        for i in range(100):
            angle = i * math.tau / 100
            x, y = math.sin(angle), -math.cos(angle)
            radius = 790 if i % 10 == 0 else 770
            ticks.line((800 + 756*x, 800 + 756*y, 800 + radius*x, 800 + radius*y),
                       fill=mix(bg, ink, 0.40 if i % 10 == 0 else 0.20), width=4)
        track = track.resize((800, 800), Image.Resampling.LANCZOS)
        base.paste(track, (CX - 400, CY - 400), track)

    count = round(args.duration * FPS)
    hold = None
    for n in range(count):
        t = n / (count - 1)
        if hold is not None:
            yield hold
            continue
        sweep = ease(t / 0.70)
        frame = base.copy()
        draw = ImageDraw.Draw(frame)
        if meter and args.progress * sweep:
            overlay = Image.new("RGBA", (1600, 1600))
            ring(overlay, accent, args.progress * sweep)
            overlay = overlay.resize((800, 800), Image.Resampling.LANCZOS)
            frame.paste(overlay, (CX - 400, CY - 400), overlay)
        elif not meter and sweep:
            w = round(155 * sweep)
            draw.rounded_rectangle((CX - w, CY + 204, CX + w, CY + 216), 6, accent)

        for text, (font, (dx, dy)), center, alpha, color in (
            (args.value, value, CY - 54, ease(0.20 + t / 0.36), ink),
            (args.label, label, CY + 116, ease((t - 0.04) / 0.38), mix(bg, ink, 0.80)),
        ):
            if alpha > 0:
                draw.text((CX - dx, center - dy + round(32 * (1 - alpha))), text,
                          font=font, fill=mix(bg, color, alpha))
        data = frame.tobytes()
        if sweep == 1:
            hold = data
        yield data


def rgb(text):
    if len(text) != 7 or not text.startswith("#"):
        raise argparse.ArgumentTypeError("Use #RRGGBB")
    return ImageColor.getrgb(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--value", required=True, help="Short value or headline")
    parser.add_argument("--label", required=True, help="One short line of context")
    parser.add_argument("--progress", type=float, help="Fraction from 0 to 1. Omit for a title.")
    parser.add_argument("--duration", type=float, default=2, help="Seconds, 0.5 to 10")
    parser.add_argument("--accent", type=rgb, default="#77EBC6")
    parser.add_argument("--background", type=rgb, default="#0B1119")
    parser.add_argument("--font", type=Path, default=next((Path(f) for f in FONTS if Path(f).is_file()), None))
    parser.add_argument("--out", type=Path, required=True, help="New .mp4 path")
    args = parser.parse_args()
    if args.progress is not None and not 0 <= args.progress <= 1:
        parser.error("--progress needs a fraction between 0 and 1.")
    if not 0.5 <= args.duration <= 10:
        parser.error("--duration must be 0.5 to 10 seconds.")
    if any(not s.strip() or len(s) > 80 or not s.isprintable() for s in (args.label, args.value)):
        parser.error("Use a short, single line for each text field.")
    if args.font is None or not args.font.is_file():
        parser.error("Supply an installed font file with --font.")
    if not shutil.which("ffmpeg"):
        parser.error("FFmpeg with libx264 is required.")
    out = args.out.expanduser().resolve()
    if out.suffix.lower() != ".mp4" or out.exists():
        parser.error("--out must be a new .mp4 file.")
    try:
        stream = frames(args)
        first = next(stream)
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            video = Path(tmp) / "render.mp4"
            cmd = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s", "1080x1920", "-r", str(FPS), "-i", "pipe:0", "-an",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                   "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)]
            with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
                encoder.stdin.write(first)
                for data in stream:
                    encoder.stdin.write(data)
            if encoder.returncode:
                raise RuntimeError(f"FFmpeg failed with exit code {encoder.returncode}")
            os.link(video, out)
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    print(out)


if __name__ == "__main__":
    main()
