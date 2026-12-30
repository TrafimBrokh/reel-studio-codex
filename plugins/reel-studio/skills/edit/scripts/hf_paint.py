"""Offline rasterizer for a normalized composition and its staged PNG assets."""

from pathlib import Path
import re
import subprocess

from PIL import Image, ImageDraw

from animate import ease
from hf_design import _font


def _plate(folder, layer, scale):
    """Keep the entire box, including letterboxing, for left-to-right wipes."""
    x, y, width, height = layer["box"]
    left, top = round(x * scale), round(y * scale)
    w = max(1, round((x + width) * scale) - left)
    h = max(1, round((y + height) * scale) - top)
    if layer["kind"] == "bar":
        plate = Image.new("RGBA", (w, h), layer["color"])
    elif layer["kind"] == "text":
        # Use the same design-space font metrics for both delivery sizes.
        plate = Image.new("RGBA", (width, height))
        font = _font(layer["size"])
        # A combining accent or descender may extend past the font's midline box.
        x0, y0, x1, y1 = font.getbbox(layer["text"], anchor="mm")
        center = max(-x0, min(width // 2, width - x1)), max(-y0, min(height // 2, height - y1))
        ImageDraw.Draw(plate).text(center, layer["text"], anchor="mm", font=font, fill=layer["color"])
        if plate.size != (w, h):
            plate = plate.resize((w, h), Image.Resampling.LANCZOS)
    elif layer["kind"] == "image":
        if not re.fullmatch(r"assets/image-[0-9]+\.png", layer["file"]):
            raise ValueError("Expected a packaged PNG for an image layer")
        plate = Image.new("RGBA", (w, h))
        with Image.open(folder / layer["file"], formats=["PNG"]) as source:
            ratio = min(w / source.width, h / source.height)
            size = max(1, round(source.width * ratio)), max(1, round(source.height * ratio))
            image = source.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
        plate.paste(image, ((w - image.width) // 2, (h - image.height) // 2))
    else:
        raise ValueError("Unsupported animation layer")
    return left, top, plate


def _state(motion, elapsed, width, scale):
    """Opacity, vertical offset and visible width, matching the CSS transitions."""
    if elapsed < 0:
        return 0, 0, 0
    amount = 1 if motion == "cut" else ease(elapsed / .32)
    if motion == "wipe":
        return 255, 0, round(width * amount)
    offset = round(28 * scale * (1 - amount)) if motion == "rise" else 0
    return round(255 * amount), offset, width


def frames(folder, spec):
    """Yield RGB24 frames in layer order. Reuse pixels while all layers hold."""
    fps, width = spec["fps"], spec["width"]
    scale = width / 1080
    layers = [(item["motion"], round(item["cue"] * fps), *_plate(Path(folder), item, scale))
              for item in spec["layers"]]
    previous = None
    for index in range(round(spec["duration"] * fps)):
        states = [_state(motion, (index - start) / fps, plate.width, scale)
                  for motion, start, _, _, plate in layers]
        if states != previous:
            frame = Image.new("RGB", (width, width * 16 // 9), spec["background"])
            for (_, _, x, y, plate), (alpha, offset, visible) in zip(layers, states):
                if not alpha or not visible:
                    continue
                if visible < plate.width:
                    plate = plate.crop((0, 0, visible, plate.height))
                mask = plate if alpha == 255 else plate.getchannel("A").point(
                    lambda a: round(a * alpha / 255))
                frame.paste(plate, (x, y + offset), mask)
            data = frame.tobytes()
            previous = states
        yield data


def render(folder, spec):
    """Encode a silent insert inside the caller's private staging directory."""
    movie = Path(folder).absolute() / "insert.mp4"
    if movie.exists() or movie.is_symlink():
        raise FileExistsError("Choose a fresh insert directory")
    width = spec["width"]
    cmd = ["ffmpeg", "-v", "error", "-n", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{width}x{width * 16 // 9}", "-r", str(spec["fps"]), "-i", "pipe:0",
           "-an", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "17",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(movie)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        for data in frames(folder, spec):
            encoder.stdin.write(data)
    if encoder.returncode:
        raise subprocess.CalledProcessError(encoder.returncode, cmd)
