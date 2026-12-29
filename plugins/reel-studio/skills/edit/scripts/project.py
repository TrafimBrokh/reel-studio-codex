"""Read, validate and assemble portable Reel Studio project files."""
import argparse
import functools
import json
import math
import os
import re
from pathlib import Path

from tracks import clean_states
from captions import FPS, read_srt, remap
from reel import dimensions, local, probe, run, spans_for

FRAME_RATES = (24, 25, 30, 50, 60)

MEDIA = {ext: kind for kind, extensions in {
    "video": "mp4 mov m4v webm mkv avi mpg mpeg mts m2ts",
    "image": "png jpg jpeg webp bmp tif tiff avif heic",
    "audio": "wav m4a aiff aif flac ogg opus mp3 aac"
}.items() for ext in extensions.split()}
BOUNDS = {"x": (.5, -4, 5), "y": (.5, -4, 5), "rotation": (0, -3600, 3600),
          "scale": (1, .05, 5), "opacity": (1, 0, 1), "volume": (1, 0, 2),
          "strength": (1, 0, 1), "saturation": (1, 0, 2), "contrast": (1, 0, 2),
          "brightness": (1, 0, 2)}
OPTIONS = {"effect": ("none", "mono", "warm", "cool", "vivid", "blur"),
           "fit": ("cover", "contain"), "mask": ("none", "circle", "rounded", "ellipse")}


def number(n, low, high, field):
    if type(n) not in (int, float) or not low <= n <= high:
        raise ValueError(f"{field} must be a number in {low}..{high}")
    return n


def integer(n, low, high, field):
    if type(n) is not int:
        raise ValueError(f"Expected an integer for {field}")
    return number(n, low, high, field)


def color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        raise ValueError("Colors must be #RRGGBB")
    return value


def string(value, limit, field):
    if not isinstance(value, str) or not value.strip() or "\0" in value or len(value) > limit:
        raise ValueError(f"Expected 1..{limit} characters for {field}")
    return value


def media_info(path):
    path = local(path)
    stat = path.stat()
    return _inspect(path, stat.st_mtime_ns, stat.st_size).copy()


@functools.lru_cache(maxsize=1024)
def _inspect(path, modified, size):
    kind = MEDIA.get(path.suffix.lower()[1:])
    if not kind:
        raise ValueError(f"Unsupported media extension: {path.name}")
    result = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                  "-format_whitelist", "mov,matroska,webm,avi,mpeg,mpegts,mpegvideo,"
                  "image2,png_pipe,jpeg_pipe,webp_pipe,tiff_pipe,bmp_pipe,wav,aiff,flac,ogg,mp3,aac",
                  "-show_streams", "-show_format", "-of", "json", str(path)])
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), {})
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    stream = audio if kind == "audio" else video
    if not stream:
        raise ValueError(f"No {kind} stream in {path.name}")
    duration = 3.0 if kind == "image" else float(stream.get("duration") or info["format"].get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Invalid duration for {path.name}")
    w, h = video.get("width", 0), video.get("height", 0)
    if any(abs(s.get("rotation", 0)) % 180 == 90 for s in video.get("side_data_list", [])):
        w, h = h, w
    return dict(kind=kind, duration=duration, width=w, height=h, audio=bool(audio),
                alpha=video.get("pix_fmt", "").startswith(("yuva", "rgba", "bgra", "argb", "gbrap")),
                codec=stream["codec_name"], audioCodec=audio.get("codec_name"))


def frames(value, fps=FPS):
    # Match the browser's positive half-frame rounding at shared boundaries.
    return math.floor(value*fps + .5 + 1e-9)/fps


def snap_clip(raw, fps):
    # Round absolute boundaries, so adjacent items stay adjacent after conversion.
    start = number(raw["at"], 0, 86400, "at")
    duration = number(raw["duration"], .5/fps, 86400, "duration")
    at = frames(start, fps)
    length = frames(frames(start + duration, fps) - at, fps)
    if not length:
        raise ValueError(f"Clip {raw['id']} needs at least one frame at {fps} fps")
    return at, length


def normalize_clip(raw, root, fps=FPS):
    if not isinstance(raw, dict):
        raise ValueError("Clip must be an object")
    at, duration = snap_clip(raw, fps)
    c = {"id": string(raw["id"], 128, "id"), "track": integer(raw["track"], 0, 31, "track"),
         "kind": raw["kind"], "at": at, "duration": duration,
         "fontSize": number(raw.get("fontSize", 64), 1, 1200, "fontSize"),
         "color": color(raw.get("color", "#FFFFFF"))}
    for field, (default, lo, hi) in dict(BOUNDS, offset=(0, 0, 86400), speed=(1, .25, 4),
                                         fadeIn=(0, 0, 86400),
                                         fadeOut=(0, 0, 86400)).items():
        c[field] = number(raw.get(field, default), lo, hi, field)
    for field, options in OPTIONS.items():
        c[field] = raw.get(field, options[0])
        if c[field] not in options:
            raise ValueError(f"Invalid {field}. Expected one of {options}")
    if c["kind"] == "text":
        c["text"] = string(raw["text"], 2000, "text")
        if "titleStyle" in raw:
            from local_fonts import clean
            c["titleStyle"] = clean(raw["titleStyle"])
        if raw.get("caption") is True:
            c["caption"] = True
    else:
        path = local(root / string(raw["path"], 4096, "path"))
        media = media_info(path)
        if c["kind"] != media["kind"]:
            raise ValueError(f"Expected {c['kind']} file for {c['id']}")
        if c["kind"] != "image":
            end = c["offset"] + c["duration"]*c["speed"]
            if c["offset"] >= media["duration"] or end > media["duration"] + max(1,c["speed"])/fps+.002:
                raise ValueError(f"{path.name} ends at {media['duration']:.3f}s, requested {end:.3f}s")
        c["path"] = str(path)
    if c["kind"] == "audio" and raw.get("role") == "voice":
        c["role"] = "voice"
    points = {}
    if not isinstance(raw.get("keyframes", []), list):
        raise ValueError("Expected a keyframe array")
    for key in raw.get("keyframes", []):
        if not isinstance(key, dict):
            raise ValueError("Each keyframe must be an object")
        t = number(key.get("t"), 0, raw["duration"]+.5/fps, "keyframe time")
        point = {"t": min(t, duration)}
        for field, (_, lo, hi) in BOUNDS.items():
            if field in key:
                point[field] = number(key[field], lo, hi, field)
        if len(point) == 1:
            raise ValueError("Keyframes need a transform, opacity, volume or effect parameter")
        # Multiple channels may be authored separately at one time. Last value wins.
        points.setdefault(point["t"], {}).update(point)
    c["keyframes"] = [points[t] for t in sorted(points)]
    if raw.get("maskPath"):
        points = raw["maskPath"]
        if not 3 <= len(points) <= 4096:
            raise ValueError("A polygon needs at least three points")
        c["maskPath"] = [[number(x,0,1,"mask x"), number(y,0,1,"mask y")] for x,y in points]
    return c


def validate(project, root, allow_empty=False, fps=None):
    if not isinstance(project, dict) or project.get("version") != 2:
        raise ValueError("Expected a Reel Studio v2 project")
    if fps is None:
        fps = project.get("fps", FPS)
    if type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError(f"Choose an integer fps from {FRAME_RATES}")
    out = dict(version=2, name=string(project.get("name", "Reel Studio"), 200, "name"), fps=fps,
               background=color(project.get("background", "#10141C")))
    for field, default in [("width",1080), ("height",1920)]:
        out[field] = integer(project.get(field, default),64,4096,field)
        if out[field]%2:
            raise ValueError(f"{field} must be even")
    if "trackSettings" in project:
        out["trackSettings"] = clean_states(project)
    if "markers" in project:
        markers = project["markers"]
        if not isinstance(markers, list) or len(markers) > 5000:
            raise ValueError("Choose at most 5000 markers")
        out["markers"] = [
            {"at": frames(number(m["at"], 0, 172800, "marker time"), fps),
             "label": string(m["label"], 100, "marker label")}
            for m in markers]
    clips = project["clips"]
    if not isinstance(clips, list) or not (allow_empty or clips):
        raise ValueError("Add at least one clip to render")
    out["clips"] = [normalize_clip(c, Path(root), fps) for c in clips]
    if len(set(c["id"] for c in out["clips"])) != len(clips):
        raise ValueError("Use unique clip IDs")
    return out


def from_plan(path, subtitles=None, fps=FPS):
    """Promote a single-source cut list into individually editable clips and captions."""
    data = json.loads(path.read_text(encoding="utf-8"))
    src = local(path.parent/data["source"])
    info = probe(src)
    if "media" in data and data["media"] != info:
        raise ValueError("Source changed since planning")
    spans = spans_for(data, info["duration"])
    clips, t = [], 0
    for i, (start, end) in enumerate(spans):
        clips.append(dict(id=f"cut-{i}", kind="video", path=str(src), track=0,
                          at=t/FPS, offset=start/FPS, duration=(end-start)/FPS, fit="contain"))
        t += end-start
    for i, item in enumerate(data.get("inserts", [])):
        asset = local(path.parent/item["path"])
        clips.append(dict(id=f"insert-{i}", kind=media_info(asset)["kind"], track=1, path=str(asset),
                          volume=0, at=item["at"], offset=item.get("offset",0), duration=item["duration"]))
    if subtitles:
        for i,(start,end,text) in enumerate(remap(read_srt(subtitles), spans)):
            clips.append(dict(id=f"caption-{i}", kind="text", track=2, text=text,
                              at=start/FPS, duration=(end-start)/FPS, y=.7, caption=True))
    # v1 edit spans and source captions always use the legacy 30 Hz clock.
    if fps != FPS:
        for clip in clips:
            clip["at"], clip["duration"] = snap_clip(clip, fps)
    return clips


def assemble(inputs, fps=FPS):
    clips, t = [], 0
    for i, source in enumerate(inputs):
        path = local(source)
        item = media_info(path)
        clips.append(dict(id=f"clip-{i}", track=0, kind=item["kind"], path=str(path),
                          at=frames(t, fps), duration=frames(item["duration"], fps), fit="contain"))
        t += clips[-1]["duration"]
    return clips


def portable(project, root):
    out = dict(project, clips=[])
    for raw in project["clips"]:
        clip = dict(raw)
        if clip.get("path"):
            clip["path"] = os.path.relpath(Path(clip["path"]).resolve(), Path(root).resolve())
        out["clips"].append(clip)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", nargs="*", type=Path, help="Local clips in sequence")
    parser.add_argument("--plan", type=Path, help="Single-source plan from reel.py")
    parser.add_argument("--captions", type=Path, help="Original source SRT for --plan")
    parser.add_argument("--name", default="Reel Studio")
    parser.add_argument("--size", default="1080x1920")
    parser.add_argument("--fps", type=int, choices=FRAME_RATES, default=FPS)
    parser.add_argument("-o", "--out", type=Path, required=True, help="New .json file")
    args = parser.parse_args()
    if (args.plan and args.media) or (args.captions and not args.plan):
        parser.error("Choose either local media or --plan with optional --captions")
    if args.out.suffix.lower() != ".json":
        parser.error("Choose an output .json file")
    try:
        w,h = dimensions({"width":1080, "height":1920}, args.size)
        clips = from_plan(args.plan, args.captions, args.fps) if args.plan else assemble(args.media, args.fps)
        for c in clips:
            if c.get("caption"):
                c["fontSize"] = round(min(.07*w,.085*h))
        project = dict(version=2, name=args.name, width=w, height=h, fps=args.fps,
                       background="#10141C", clips=clips)
        validate(project, args.out.parent, allow_empty=True)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(portable(project, args.out.parent), file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(args.out.resolve())
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
