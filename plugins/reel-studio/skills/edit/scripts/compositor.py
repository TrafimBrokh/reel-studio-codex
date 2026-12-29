"""Local multi-track compositor for v2 timelines. macOS, Core Image, FFmpeg and Pillow."""
import bisect
import ctypes
import functools
import hashlib
import json
import math
import os
import platform
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from animate import FONTS

FF = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-filter_threads", "2"]
PROPERTIES = ("x", "y", "scale", "rotation", "opacity", "strength", "saturation", "contrast", "brightness")
DEFAULTS = (.5, .5, 1, 0, 1, 1, 1, 1, 1)
EFFECTS = ("none", "mono", "warm", "cool", "vivid", "blur")


@functools.lru_cache(maxsize=1)
def _load():
    if platform.system() != "Darwin":
        raise RuntimeError("The multi-track renderer needs macOS and Swift command line tools.")
    src = Path(__file__).with_suffix(".swift")
    cache = Path.home() / "Library/Caches/reel-studio"
    cache.mkdir(parents=True, exist_ok=True)
    label = hashlib.sha256(src.read_bytes() + platform.machine().encode()).hexdigest()[:20]
    dest = cache / f"compositor-{label}.dylib"
    if not dest.is_file():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            lib = Path(tmp)/"compositor.dylib"
            compiled = subprocess.run(["swiftc", "-O", "-emit-library", str(src), "-o", str(lib)],
                                      text=True, capture_output=True)
            if compiled.returncode:
                raise RuntimeError(f"Cannot build Core Image helper: {compiled.stderr[-1500:]}")
            lib.replace(dest)
    engine = ctypes.CDLL(str(dest))
    ptr, integer, real = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_double
    engine.rs_create.argtypes = [integer] * 3
    engine.rs_create.restype = ptr
    engine.rs_layer.argtypes = [ptr] * 3 + [integer] * 3 + [real] * 11
    engine.rs_layer.restype = None
    engine.rs_draw.argtypes = [ptr, ptr]
    engine.rs_draw.restype = None
    engine.rs_destroy.argtypes = [ptr]
    engine.rs_destroy.restype = None
    return engine


def _properties(clip):
    curves = []
    for field, initial in zip(PROPERTIES, DEFAULTS):
        samples = {0: clip.get(field, initial)}
        for point in clip.get("keyframes", ()):
            if field in point:
                samples[point["t"]] = point[field]
        curves.append((sorted(samples), samples))
    return curves


def _value(curve, t):
    times, samples = curve
    right = bisect.bisect_right(times, t)
    a = times[right - 1]
    if right == len(times):
        return samples[a]
    b = times[right]
    return samples[a] + (samples[b] - samples[a]) * ((t - a) / (b - a))


def _text(clip, width):
    """Rasterise an independent title at double size for smooth animated edges."""
    size = int(round(2 * clip.get("fontSize", 64)))
    style = clip.get("titleStyle")
    if style:
        from local_fonts import resolve
        font_file = resolve(style)
    else:
        font_file = next((p for p in FONTS if Path(p).is_file()), None)
    if not font_file:
        raise ValueError("Install a supported bold font (e.g. Arial Bold)")
    font = ImageFont.truetype(font_file, size)
    stroke = round(style["outline"]*size) if style else max(1, round(.075*size))
    shadow = round(style["shadow"]*size) if style else 0
    lines = []
    for para in clip["text"].split("\n"):
        line = ""
        for word in para.split():
            test = f"{line} {word}".strip()
            if line and font.getlength(test) > 2 * width * .86:
                lines.append(line)
                line = word
            else:
                line = test
        lines.append(line)
    spacing = round(1.12 * size)
    w = math.ceil(max(map(font.getlength, lines))) + 4*stroke + 2*shadow + 4
    h = spacing * len(lines) + 4*stroke + 2*shadow + 4
    if w * h > 32_000_000:
        raise ValueError("Split long titles into shorter text clips")
    card = Image.new("RGBA", (w, h))
    pen = ImageDraw.Draw(card)
    for i, line in enumerate(lines):
        y = h / 2 + (i-(len(lines)-1)/2) * spacing
        if shadow:
            pen.text((w/2 + shadow*.5, y + shadow), line, font=font, anchor="mm",
                     fill="#000000AC", stroke_width=stroke, stroke_fill="#000000AC")
        pen.text((w/2, y), line, font=font, anchor="mm", fill=clip.get("color", "#FFFFFF"),
                 stroke_width=stroke, stroke_fill="#101118")
    return card.tobytes(), (w, h), (w/2, h/2)


def _mask(clip, size):
    kind, points = clip.get("mask", "none"), clip.get("maskPath")
    if not points and kind == "none":
        return None
    factor = 2 if max(size) <= 2160 else 1
    w, h = (n * factor for n in size)
    matte = Image.new("L", (w, h))
    pen = ImageDraw.Draw(matte)
    if points:
        pen.polygon([(x * (w-1), y * (h-1)) for x, y in points], fill=255)
    elif kind == "rounded":
        pen.rounded_rectangle((0, 0, w-1, h-1), radius=min(w, h)*.12, fill=255)
    elif kind == "ellipse":
        pen.ellipse((0, 0, w-1, h-1), fill=255)
    elif kind == "circle":
        r = (min(w, h)-1) / 2
        cx, cy = (w-1) / 2, (h-1) / 2
        pen.ellipse((cx-r, cy-r, cx+r, cy+r), fill=255)
    else:
        raise ValueError(f"Unknown mask {kind}")
    if factor > 1:
        matte = matte.resize(size, Image.Resampling.LANCZOS)
    return matte.tobytes()


@functools.lru_cache(maxsize=512)
def _probe(path, mtime):
    probe = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                            "-select_streams", "V:0", "-show_entries",
                            "stream=width,height,sample_aspect_ratio:stream_side_data=rotation",
                            "-of", "json", str(path)], text=True, capture_output=True)
    streams = json.loads(probe.stdout).get("streams") if probe.returncode == 0 else None
    if not streams:
        raise ValueError(f"Cannot read visual asset {path.name}. {probe.stderr[-500:]}")
    item = streams[0]
    w, h = item["width"], item["height"]
    sar = item.get("sample_aspect_ratio", "1:1")
    if ":" in sar:
        a, b = map(int, sar.split(":"))
        if a > 0 and b > 0:
            w *= a/b
    rotation = next((s["rotation"] for s in item.get("side_data_list", []) if "rotation" in s), 0)
    return (h, w) if abs(rotation) % 180 == 90 else (w, h)


def _source(clip, canvas, fps, frames, peak_scale):
    """Decode just this clip. Pre-crop and preserve extra detail during animated zooms."""
    path = Path(clip["path"])
    sw, sh = _probe(path, path.stat().st_mtime_ns)
    width, height = canvas
    filters = []
    cmd = FF + ["-threads", "2"]
    if clip["kind"] == "video":
        offset = clip.get("offset", 0)
        if offset:
            cmd += ["-ss", str(offset)]
        # Keep the first presentation frame when accelerating. Pad only the end
        # of a source where rounding could leave the last frame unavailable.
        rate = fps / clip.get("speed", 1)
        filters += [f"fps=fps={rate:.9f}:start_time=0:round=up", "tpad=stop_mode=clone:stop=2"]
    if clip.get("fit", "cover") == "contain":
        fit = min(width/sw, height/sh)
        dw, dh = sw*fit, sh*fit
    else:
        fit = max(width/sw, height/sh)
        dw, dh = width, height
        # This crop follows autorotation and precedes user transforms.
        filters += [f"crop=w=round(iw*{width/(sw*fit):.12f}):h=round(ih*{height/(sh*fit):.12f}):exact=1"]
    extra = max(1, min(peak_scale, 1/fit, 4096/max(dw, dh)))
    dims = max(1, round(dw * extra)), max(1, round(dh * extra))
    filters += [f"scale={dims[0]}:{dims[1]}:flags=lanczos", "setsar=1", "format=rgba"]
    cmd += ["-protocol_whitelist", "file", "-i", str(path), "-map", "0:V:0", "-vf", ",".join(filters), "-an",
            "-frames:v", str(frames), "-threads", "1", "-f", "rawvideo", "pipe:1"]
    return cmd, dims, (dw, dh)


def _error(file):
    file.seek(0)
    return file.read().decode("utf-8", "replace")[-1400:]


class _Layer:
    def __init__(self, clip, canvas, fps, frames):
        self.clip, self.canvas = clip, canvas
        self.curves = _properties(clip)
        self.effect = EFFECTS.index(clip.get("effect", "none"))
        self.pixels, self.decoder, self.log = None, None, None
        self.still = clip["kind"] != "video"
        if clip["kind"] == "text":
            self.pixels, self.dims, self.display = _text(clip, canvas[0])
        else:
            peak_scale = max(self.curves[2][1].values())
            cmd, self.dims, self.display = _source(clip, canvas, fps, 1 if self.still else frames, peak_scale)
        self.mask = _mask(clip, self.dims)
        if self.pixels is None:
            self.log = tempfile.TemporaryFile()
            self.decoder = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=self.log)

    def close(self):
        if self.decoder is not None:
            if self.decoder.poll() is None:
                self.decoder.kill()
            self.decoder.stdout.close()
            self.decoder.wait()
            self.log.close()
            self.decoder = None

    def draw(self, engine, session, t):
        if self.decoder:
            nbytes = self.dims[0] * self.dims[1] * 4
            if not self.still or self.pixels is None:
                self.pixels = self.decoder.stdout.read(nbytes)
                if len(self.pixels) != nbytes:
                    raise ValueError(f"Short frame at {t:.3f}s in {self.clip['path']}. {_error(self.log)}")
        x, y, scale, angle, opacity, strength, saturation, contrast, brightness = (
            _value(c, t) for c in self.curves)
        fade_in, fade_out = self.clip.get("fadeIn", 0), self.clip.get("fadeOut", 0)
        opacity *= min(1, t/fade_in if fade_in else 1,
                       (self.clip["duration"]-t)/fade_out if fade_out else 1)
        if opacity <= 0:
            return
        w, h = self.dims
        sx, sy = self.display[0]/w * scale, self.display[1]/h * scale
        blur = min(self.canvas) * .012 * w/self.display[0]
        engine.rs_layer(session, self.pixels, self.mask, w, h, self.effect, blur,
                        x*self.canvas[0], y*self.canvas[1], sx, sy, angle, opacity,
                        strength, saturation, contrast, brightness)


def render_video(project: dict, output: Path, progress=None) -> None:
    """Render a validated project to a new silent H.264 file without touching the inputs."""
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    width, height, fps = project["width"], project["height"], project.get("fps", 30)
    clips = sorted(project["clips"], key=lambda c: c["track"])
    spans = [(round(c["at"] * fps), round(c["duration"] * fps)) for c in clips]
    total = max(start + count for start, count in spans)
    if total < 1:
        raise ValueError("Empty timeline")
    engine = _load()
    session = engine.rs_create(width, height, int(project.get("background", "#10141C")[1:], 16))
    layers = {}
    try:
        canvas = bytearray(width * height * 4)
        buf = (ctypes.c_ubyte * len(canvas)).from_buffer(canvas)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp, tempfile.TemporaryFile() as logs:
            video = Path(tmp) / "video.mp4"
            cmd = FF + ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{width}x{height}", "-r", str(fps),
                        "-i", "pipe:0", "-an", "-vf", "scale=out_color_matrix=bt709,format=yuv420p",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-colorspace", "bt709",
                        "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(video)]
            encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=logs)
            try:
                for frame in range(total):
                    for i, (start, count) in enumerate(spans):
                        clip = clips[i]
                        if clip["kind"] == "audio":
                            continue
                        if frame == start:
                            layers[i] = _Layer(clip, (width, height), fps, count)
                        if start <= frame < start + count:
                            layers[i].draw(engine, session, (frame - start)/fps)
                        elif frame == start + count and i in layers:
                            layers.pop(i).close()
                    engine.rs_draw(session, buf)
                    encoder.stdin.write(canvas)
                    if progress and frame % 5 == 0:
                        progress((frame+1) / total)
                encoder.stdin.close()
                if encoder.wait():
                    raise RuntimeError("FFmpeg encoder failed: " + _error(logs))
            except BrokenPipeError as error:
                raise RuntimeError("FFmpeg pipe closed: " + _error(logs)) from error
            finally:
                if encoder.poll() is None:
                    encoder.kill()
                encoder.wait()
                if not encoder.stdin.closed:
                    encoder.stdin.close()
            os.link(video, output)
    finally:
        engine.rs_destroy(session)
        for layer in layers.values():
            layer.close()
    if progress:
        progress(1.0)
