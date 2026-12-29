"""Turn one marked frame and a short editing instruction into a new v2 timeline."""
import argparse
import base64
import copy
import io
import json
import math
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

from compositor import _probe, _properties, _value
from project import FRAME_RATES, color, frames, number, portable, string, validate
from reel import local

MAX_ENCODED = 8 * 1024**2
FIELDS = {"screenshot", "clean", "color", "prompt", "at", "duration", "clip"}


def screenshot(value):
    """Only decode inline pixels. Caller-supplied filenames and URLs never reach Pillow."""
    try:
        raw = base64.b64decode(value, validate=True)
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as src:
            if min(src.size) < 16 or max(src.size) > 4096 or getattr(src, "is_animated", False):
                raise ValueError("Use a still screenshot, 16 to 4096 pixels per side")
            upright = ImageOps.exif_transpose(src)
            if "A" in upright.getbands() or "transparency" in upright.info:
                opaque = Image.new("RGB", upright.size)
                rgba = upright.convert("RGBA")
                opaque.paste(rgba, mask=rgba.getchannel("A"))
                return opaque
            return upright.convert("RGB")
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Use a base64 encoded PNG or JPEG frame") from exc


def single_mark(mask):
    """Separate the stroke from small noise and reject multiple large marks."""
    # Group nearby pixels on a bounded grid. Refine the bounds on the full-size mask.
    grid = mask.copy()
    grid.thumbnail((512, 512), Image.Resampling.BOX)
    w, h = grid.size
    stride = w + 2
    pixels = bytearray(ImageOps.expand(grid, 1).point(lambda x: 255 if x >= 18 else 0).tobytes())
    regions = []
    pos = 0
    while True:
        pos = pixels.find(b"\xff", pos)
        if pos < 0:
            break
        pixels[pos] = 0
        stack = [pos]
        left, top, right, bottom, count = w, h, 0, 0, 0
        while stack:
            p = stack.pop()
            y, x = divmod(p, stride)
            left, top = min(left, x-1), min(top, y-1)
            right, bottom = max(right, x), max(bottom, y)
            count += 1
            for d in (-stride-1, -stride, -stride+1, -1, 1, stride-1, stride, stride+1):
                if pixels[p+d]:
                    pixels[p+d] = 0
                    stack.append(p+d)
        if count >= 5:
            regions.append((count, left, top, right, bottom))
    if not regions:
        raise ValueError("No clear mark found. Draw a thicker outline or supply a clean frame")
    regions.sort(reverse=True)
    count, l, t, r, b = regions[0]
    if count > .35*w*h or (len(regions) > 1 and regions[1][0] >= .2*count):
        raise ValueError("Mark just one area per screenshot. Check the clean frame and color")
    sx, sy = mask.width/w, mask.height/h
    x, y = int(l*sx), int(t*sy)
    box = mask.crop((x, y, math.ceil(r*sx), math.ceil(b*sy))).getbbox()
    if not box:
        raise ValueError("No clear mark found")
    return ((x+box[0])/mask.width, (y+box[1])/mask.height,
            (x+box[2])/mask.width, (y+box[3])/mask.height)


def region(note, width, height):
    marked = screenshot(note["screenshot"])
    if abs(marked.width * height / (marked.height * width) - 1) > .015:
        raise ValueError("Crop the screenshot to the entire video canvas without player controls")
    if "clean" in note:
        clean = screenshot(note["clean"])
        if clean.size != marked.size:
            raise ValueError("Use the same screenshot before and after drawing the mark")
        mask = Image.new("L", marked.size)
        for channel in "RGB":
            delta = ImageChops.difference(marked.getchannel(channel), clean.getchannel(channel))
            mask = ImageChops.lighter(mask, delta)
        mask = mask.point(lambda x: 255 if x >= 48 else 0)
    else:
        mask = Image.new("L", marked.size, 255)
    if "color" in note or "clean" not in note:
        ink = bytes.fromhex(color(note.get("color", "#ff0000"))[1:])
        for channel, value in zip("RGB", ink):
            match = marked.getchannel(channel).point(lambda x: 255 if abs(x-value) <= 55 else 0)
            mask = ImageChops.darker(mask, match)
    return single_mark(mask)


def instruction(value):
    prompt = string(value, 500, "prompt").strip().rstrip(".!")
    prompt.encode("utf-8")
    if re.fullmatch(r"(?:blur|размой|заблюрь|замыль)(?: (?:this|the|marked|selected|area|spot|here|"
                    r"region|this part|эту|вот|тут|здесь|выделенную|отмеченную|область|место|это))*",
                    prompt, re.I):
        return "blur", None
    if re.fullmatch(r"(?:move|перемести|перенеси|сдвинь) (?:the )?(?:title|text|caption|заголовок|текст|титр)"
                    r"(?: here| to (?:the )?marked area| сюда| в выделенную область)?", prompt, re.I):
        return "move", None
    match = re.fullmatch(r'(?:add|insert|добавь|вставь)(?: (?:text|title|текст|надпись|заголовок))?'
                         r'(?: here| сюда)?\s*:?[ ]*(?:"([^"]+)"|«([^»]+)»|“([^”]+)”)(?: here| сюда)?',
                         prompt, re.I)
    if match:
        return "text", string(next(t for t in match.groups() if t), 200, "title").strip()
    raise ValueError('Use blur this area, move title here, or add text "Your title"')


def move(clip, time, x, y):
    # Shift the entire path by the difference at the reviewed frame.
    if "keyframes" in clip:
        clip["keyframes"] = [dict(k) for k in clip["keyframes"]]
    for field, curve, target in zip(("x", "y"), _properties(clip), (x, y)):
        delta = target - _value(curve, time)
        clip[field] = number(clip.get(field, .5) + delta, -4, 5, field)
        for key in clip.get("keyframes", []):
            if field in key:
                key[field] = number(key[field] + delta, -4, 5, field)


def blur(clip, width, height, box, at, duration, elapsed, ident):
    if (clip.get("maskPath") or clip.get("mask", "none") != "none" or clip.get("effect", "none") != "none"
            or clip.get("opacity", 1) != 1 or clip.get("fadeIn") or clip.get("fadeOut")
            or any(set(k) - {"t", "volume", "strength"} for k in clip.get("keyframes", []))):
        raise ValueError("Select an opaque shot with a static transform and no existing masks, fades or effects")
    dw, dh = width, height
    if clip.get("fit") == "contain":
        path = Path(clip["path"])
        if not path.is_absolute():
            raise ValueError("Resolve trusted project media before revising a contain layer")
        sw, sh = _probe(path, path.stat().st_mtime_ns)
        fit = min(width/sw, height/sh)
        dw, dh = sw*fit, sh*fit
    # Invert the renderer's transform from upper-left canvas to local layer coordinates.
    angle = math.radians(clip.get("rotation", 0))
    c, s, scale = math.cos(angle), math.sin(angle), clip.get("scale", 1)
    left, top, right, bottom = box
    mask = []
    for x, y in ((left, top), (right, top), (right, bottom), (left, bottom)):
        dx, dy = (x - clip.get("x", .5))*width, (y - clip.get("y", .5))*height
        u = .5 + (dx*c + dy*s) / (dw*scale)
        v = .5 + (dy*c - dx*s) / (dh*scale)
        if min(u, v) < -1e-8 or max(u, v) > 1+1e-8:
            raise ValueError("Keep the entire marked rectangle inside the chosen shot")
        mask.append([min(1, max(0, u)), min(1, max(0, v))])
    # Strength and its keys are inert on an unfiltered shot. Give the new blur its own value.
    return dict(clip, id=ident, at=at, duration=duration, volume=0, keyframes=[],
                offset=clip.get("offset", 0) + elapsed*clip.get("speed", 1),
                maskPath=mask, effect="blur", strength=1)


def revise(project, notes):
    """Return a fresh editable copy. Only a trusted, validated project supplies media paths."""
    if not isinstance(notes, list) or not 1 <= len(notes) <= 8:
        raise ValueError("Supply one to eight markup notes")
    if project.get("version") != 2 or not project.get("clips"):
        raise ValueError("Use a nonempty v2 timeline")
    fps = project.get("fps", 30)
    if type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError("Unsupported frame rate")
    width, height = project.get("width", 1080), project.get("height", 1920)
    result = copy.deepcopy(project)
    clips = result["clips"]
    settings = result.get("trackSettings", {})
    stop = frames(max(c["at"] + c["duration"] for c in clips), fps)
    used = {c["id"] for c in clips}
    budget = MAX_ENCODED
    for note in notes:
        if not isinstance(note, dict) or set(note) - FIELDS or "screenshot" not in note:
            raise ValueError("Supply screenshot, prompt and supported optional fields")
        for field in ("screenshot", "clean"):
            if field in note:
                budget -= len(string(note[field], MAX_ENCODED, field))
        if budget < 0:
            raise ValueError("Limit inline images to 8 MiB of base64 in total")
        action, title = instruction(note.get("prompt"))
        target = string(note["clip"], 128, "clip") if "clip" in note else None
        if (action == "text" and target) or (action == "move" and "duration" in note):
            raise ValueError("Use clip only for existing layers and duration only for new layers")
        start = number(note.get("at", 0), 0, 86400, "at")
        at = frames(start, fps)
        duration = number(note.get("duration", 2), .5/fps, 86400, "duration")
        end = min(stop, frames(start + duration, fps))
        if at >= end:
            raise ValueError("Choose at least one frame within the timeline")
        box = region(note, width, height)
        x, y = (box[0]+box[2])/2, (box[1]+box[3])/2
        index = len(used)+1
        while f"markup-{action}-{index}" in used:
            index += 1
        ident = f"markup-{action}-{index}"
        used.add(ident)
        if action == "text":
            track = max((c["track"] for c in clips if not settings.get(str(c["track"]), {}).get("hidden")),
                        default=-1)
            track = next((i for i in range(track+1, 32) if str(i) not in settings), track)
            if track < 0:
                raise ValueError("Enable a visible track for new text")
            size = max(1, round(min(.07*min(width, height), 1.8*width*min(x, 1-x)/len(title),
                                    1.4*height*min(y, 1-y))))
            clips.append(dict(kind="text", id=ident, track=track, at=at, duration=frames(end-at, fps),
                              text=title, x=x, y=y, fontSize=size))
            continue
        kinds = ("text",) if action == "move" else ("video", "image")
        selected = [c for c in clips if c["kind"] in kinds and (not target or c["id"] == target)
                    and frames(c["at"], fps) <= at < frames(c["at"]+c["duration"], fps)
                    and not settings.get(str(c["track"]), {}).get("hidden")]
        if len(selected) != 1:
            raise ValueError("Specify the ID of one visible, active clip in the clip field")
        clip = selected[0]
        elapsed = frames(at - frames(clip["at"], fps), fps)
        if action == "move":
            move(clip, elapsed, x, y)
        else:
            end = min(end, frames(clip["at"]+clip["duration"], fps))
            patch = blur(clip, width, height, box, at, frames(end-at, fps), elapsed, ident)
            clips.insert(clips.index(clip)+1, patch)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("screenshot", type=Path)
    parser.add_argument("--clean", type=Path)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--color", help="Marker color in #RRGGBB")
    parser.add_argument("--clip", help="Target clip ID")
    parser.add_argument("--at", type=float, default=0)
    parser.add_argument("--duration", type=float)
    parser.add_argument("--out", "-o", type=Path, required=True, help="New project JSON")
    args = parser.parse_args()
    try:
        path = local(args.project)
        if args.out.suffix.lower() != ".json":
            raise ValueError("Choose a new .json file")
        data = json.loads(path.read_text(encoding="utf-8"))
        validate(data, path.parent)
        for clip in data["clips"]:
            if clip.get("path"):
                clip["path"] = str((path.parent / clip["path"]).resolve())
        note = {k: v for k, v in vars(args).items() if k in FIELDS and v is not None}
        for field in ("screenshot", "clean"):
            if field in note:
                image = local(note[field])
                if image.stat().st_size > MAX_ENCODED:
                    raise ValueError("Screenshot too large")
                note[field] = base64.b64encode(image.read_bytes()).decode("ascii")
        edited = revise(data, [note])
        validate(edited, path.parent)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(portable(edited, args.out.parent), ensure_ascii=False, allow_nan=False, indent=2)
        with args.out.open("x", encoding="utf-8") as file:
            file.write(payload+"\n")
        print(args.out.resolve())
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
