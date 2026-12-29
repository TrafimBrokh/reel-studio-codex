"""Opt-in local measurements for a selected reference moment."""
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageStat

from local_fonts import installed

RATE = 24


def vision(paths):
    if sys.platform != "darwin" or not shutil.which("swift"):
        raise ValueError("Vision text detection requires macOS and Swift")
    result = subprocess.run(["swift", str(Path(__file__).with_name("stylematch.swift")), "--glyphs"],
                            input=json.dumps(list(map(str, paths))), text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr[-350:])
    rows = json.loads(result.stdout)
    if len(rows) != len(paths):
        raise ValueError("Incomplete text measurements")
    return rows


def silhouette(mask):
    area = mask.getbbox()
    if not area:
        return None
    glyphs = mask.crop(area)
    return glyphs.resize((192, 32), Image.Resampling.BILINEAR), glyphs.width/glyphs.height


def choose_face(mask, words):
    """Compare normalized strokes and aspect ratios. OCR stays in this process."""
    shape = silhouette(mask)
    fallback = dict(family="Arial", bold=True)
    if not shape or not words or len(words) > 100:
        return fallback
    target, ratio = shape
    best, choice = math.inf, fallback
    for (family, bold), path in installed().items():
        try:
            font = ImageFont.truetype(str(path), 38)
            left, top, right, bottom = font.getbbox(words)
            if not (0 < right-left <= 8000 and 0 < bottom-top <= 200):
                continue
            sample = Image.new("L", (right-left, bottom-top))
            ImageDraw.Draw(sample).text((-left, -top), words, fill=255, font=font)
            candidate = silhouette(sample)
        except (ValueError, OSError):
            continue
        if not candidate:
            continue
        glyphs, aspect = candidate
        diff = ImageStat.Stat(ImageChops.difference(target, glyphs)).mean[0]
        score = diff + 95*abs(math.log(ratio/aspect))
        if score < best:
            best, choice = score, dict(family=family, bold=bold)
    return choice


def typography(path, box, words):
    x, y, h, w = box
    with Image.open(path) as frame:
        # Keep a band around the letters to estimate background and shadow.
        pad = max(3, round(h*frame.height*.32))
        left = round((x-w/2)*frame.width)
        top = round((y-h/2)*frame.height)
        width = max(1, round(w*frame.width))
        height = max(1, round(h*frame.height))
        crop = frame.crop((left-pad, top-pad, left+width+pad, top+height+pad)).convert("RGB")
    luma = crop.convert("L")
    area = (pad, pad, pad+width, pad+height)
    outside = Image.new("L", crop.size, 255)
    outside.paste(0, area)
    bg = ImageStat.Stat(luma, outside).median[0]
    line = luma.crop(area)
    histogram = line.histogram()

    def quantile(p):
        wanted = width*height*p
        for tone, count in enumerate(histogram):
            wanted -= count
            if wanted <= 0:
                return tone
        return 255

    lo, hi = quantile(.06), quantile(.94)
    # A dark outer stroke can cover more space than the light fill.
    bright = hi-bg >= (bg-lo)*.62 or (hi > 219 and bg < 212)
    ink = hi if bright else lo
    threshold = (bg+ink)/2
    mask = line.point(lambda v: 255 if (v > threshold if bright else v < threshold) else 0)
    if not mask.getbbox() or abs(ink-bg) < 14:
        return {}
    color = [round(v) for v in ImageStat.Stat(crop.crop(area), mask).median]
    style = choose_face(mask, words)
    # Thin dark rings suggest an outline. Additional ink below indicates shadow.
    dark = luma.point(lambda v: 255 if v < min(110, bg*.62) else 0)
    core = Image.new("L", crop.size)
    core.paste(mask, area)
    ring = core
    stroke = 0

    def coverage(region):
        return ImageStat.Stat(dark, region).mean[0]/255 if region.getbbox() else 0

    for offset in range(1, min(pad, round(height*.16))+1):
        next_ring = ring.filter(ImageFilter.MaxFilter(3))
        # Allow a partially antialiased edge in the first ring.
        if coverage(ImageChops.subtract(next_ring, ring)) < (.55 if offset == 1 else .65):
            break
        stroke, ring = offset, next_ring
    delta = max(2, round(height*.12))
    lower = coverage(ImageChops.subtract(ImageChops.offset(ring, delta//2, delta), ring))
    upper = coverage(ImageChops.subtract(ImageChops.offset(ring, -delta//2, -delta), ring))
    style.update(outline=round(stroke/height*.8, 3), shadow=.09 if lower-upper > .23 else 0)
    # Vision often includes the shadow and margin. Use the actual ink height.
    _, y1, _, y2 = mask.getbbox()
    ink_box = (x, y+h*((y1+y2)/(2*height)-.5), h*(y2-y1)/height)
    return dict(textBox=[round(n, 4) for n in ink_box], textRGB=color, titleStyle=style)


def transition(frames):
    """Classify a short sequence of low-resolution, equally spaced RGB samples."""
    if len(frames) < 3:
        return None
    def distance(a, b):
        return statistics.mean(ImageStat.Stat(ImageChops.difference(a, b)).mean)

    values = [ImageStat.Stat(im.convert("L")).mean[0] for im in frames]
    for name, curve in (("dip", values), ("flash", [255-y for y in values])):
        middle = curve.index(min(curve))
        if not 0 < middle < len(curve)-1:
            continue
        depth = min(max(curve[:middle]), max(curve[middle+1:]))-curve[middle]
        if curve[middle] < 29 and depth > 65:
            count = sum(y-curve[middle] < depth*.9 for y in curve)
            return dict(kind=name, seconds=round(max(3, count)/RATE, 3))
    steps = [distance(a, b) for a, b in zip(frames, frames[1:])]
    peak = max(steps)
    if peak >= 18 and peak > 4*statistics.median(steps):
        return dict(kind="cut", seconds=0)
    full = distance(frames[0], frames[-1])
    if full < 20 or peak > full*.5 or sum(steps) > 1.65*full:
        return None
    interior = [(i, distance(im, frames[0])/full) for i, im in enumerate(frames)]
    interior = [(i, t) for i, t in interior if .05 < t < .95]
    if len(interior) < 2:
        return None
    error = statistics.mean(distance(frames[i], Image.blend(frames[0], frames[-1], t))
                            for i, t in interior)
    if error > .13*full:
        return None
    return dict(kind="dissolve", seconds=round((len(interior)+1)/RATE, 3))


def sample_transition(src, info, start, end):
    center = (start+end)/2
    low, high = max(start, center-.75), min(end, center+.75)
    if high-low < 3/RATE:
        return None
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(low), "-protocol_whitelist", "file",
           "-i", str(src), "-map", f"0:{info['index']}", "-an", "-t", str(high-low),
           "-vf", f"fps={RATE},scale=48:32", "-pix_fmt", "rgb24", "-threads", "1",
           "-f", "rawvideo", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode:
        raise ValueError("Could not decode the transition")
    stride = 48*32*3
    return transition([Image.frombytes("RGB", (48, 32), proc.stdout[i:i+stride])
                       for i in range(0, len(proc.stdout), stride)])


def apply_transition(left, right, spec, fps):
    """Never move a cut or alter source audio. Return an optional silent overlay."""
    kind = spec["kind"]
    if kind == "cut":
        return None
    span = min(round(spec["seconds"]*fps), round(left["duration"]*fps),
               round(right["duration"]*fps))
    if span < 2:
        raise ValueError("Use a longer pair of shots for this transition")
    if kind == "dissolve":
        # Fade up the incoming picture over the outgoing one. Use preroll when
        # available. Otherwise replay its opening at quarter speed under the mix.
        seconds = span/fps
        speed, offset = right.get("speed", 1), right.get("offset", 0)
        if offset < speed*seconds:
            speed = .25
        layer = {k: v for k, v in right.items() if k in (
            "kind", "path", "track", "fit", "x", "y", "scale", "rotation", "opacity",
            "effect", "strength", "saturation", "contrast", "brightness", "mask", "maskPath")}
        layer.update(id="mix-"+right["id"][:120], at=max(0, right["at"]-seconds), duration=seconds,
                     volume=0, fadeIn=seconds, speed=speed, offset=max(0, offset-speed*seconds))
        return layer
    if kind not in ("flash", "dip"):
        raise ValueError("Unknown transition")
    amount = 2 if kind == "flash" else 0
    seconds = max(1, span//2)/fps
    for clip, incoming in ((left, False), (right, True)):
        length = clip["duration"]
        start, stop = (0, seconds) if incoming else (max(0, length-seconds), length)
        base = clip.get("brightness", 1)
        keys = clip.setdefault("keyframes", [])
        if any("brightness" in k and start <= k["t"] <= stop for k in keys):
            raise ValueError("Transition overlaps existing brightness keys")
        keys += [dict(t=start, brightness=amount if incoming else base),
                 dict(t=stop, brightness=base if incoming else amount)]
        keys.sort(key=lambda k: k["t"])
    return None
