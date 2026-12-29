"""Transfer an edit's rhythm and approximate look to a new local media selection."""
import argparse
import array
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageStat

from captions import FPS, read_srt
from project import media_info, portable, validate
from reel import dimensions, local, probe, run
from scenes import cuts, grab, intervals


def color_stats(path):
    with Image.open(path) as frame:
        thumb = frame.convert("RGB")
        thumb.thumbnail((96, 96))
        red, _, blue = ImageStat.Stat(thumb).mean
        saturation = ImageStat.Stat(thumb.convert("HSV").getchannel("S")).mean[0]
    return {"warmth": round(red-blue, 2), "saturation": round(saturation, 2)}


def look(target, source):
    if target["saturation"] < 15:
        return "mono"
    delta = target["warmth"]-source["warmth"]
    if abs(delta) > 18:
        return "warm" if delta > 0 else "cool"
    return "vivid" if target["saturation"]-source["saturation"] > 25 else "none"


def text_zones(paths):
    if sys.platform != "darwin" or not shutil.which("swift"):
        raise ValueError("Vision text detection requires macOS and Swift")
    proc = subprocess.run(["swift", str(Path(__file__).with_suffix(".swift"))],
                          input=json.dumps(list(map(str, paths))), text=True, capture_output=True)
    if proc.returncode:
        raise ValueError(proc.stderr[-350:])
    boxes = json.loads(proc.stdout)
    if len(boxes) != len(paths):
        raise ValueError("Incomplete text measurements")
    return [[round(x, 4) for x in box] for box in boxes]


def levels(path):
    """Retain a loudness contour only, with one RMS measurement every half second."""
    graph = ("aresample=48000:async=1:first_pts=0,asetnsamples=n=24000:p=0,"
             "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level,"
             "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-")
    result = run(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
                  "-i", str(path), "-map", "0:a:0", "-af", graph, "-f", "null", "-"])
    return [round(max(-80, float(level)), 1) for level in
            re.findall(r"lavfi\.astats\.Overall\.RMS_level=([^\s]+)", result.stdout)]


def shape_bed(src, db, seconds, work, dest):
    """Apply a smoothed gain contour to user-provided audio, keeping stereo intact."""
    if not db or max(db) < -75:
        raise ValueError("Choose a reference with audible sound or omit --bed")
    peak = max(db)
    gains = [10**(max(-24, sample-peak)/20) for sample in db]
    control = array.array("f")
    for i in range(math.ceil(seconds*100)+100):
        pos = min(len(gains)-1, max(0, i/50-.5))
        t = int(pos)
        control.append(gains[t]+(pos-t)*(gains[min(t+1, len(gains)-1)]-gains[t]))
    if sys.byteorder == "big":
        control.byteswap()
    curve = work/"gain.f32"
    curve.write_bytes(control.tobytes())
    graph = ("[0:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad[bed];"
             "[1:a]aresample=48000,pan=stereo|c0=c0|c1=c0[gain];"
             "[bed][gain]amultiply[out]")
    run(["ffmpeg", "-v", "error", "-nostdin", "-n", "-protocol_whitelist", "file",
         "-i", str(src), "-f", "f32le", "-ar", "100", "-ac", "1", "-i", str(curve),
         "-filter_complex", graph, "-map", "[out]", "-t", str(seconds),
         "-map_metadata", "-1", "-c:a", "pcm_s16le", str(dest)])


def measure(src, info, threshold, scan_text, work):
    seconds = info["duration"]
    spans = list(intervals(seconds, cuts(src, info, threshold), seconds))
    profile = {"fps": FPS, "shots": [], "audioDbHalfSeconds": levels(src) if info["audio"] else [],
               "notes": []}
    samples = []
    for i, (start, end) in enumerate(spans):
        path = work/f"sample-{i}.jpg"
        grab(src, info, start, end, path)
        samples.append(path)
        a, b = round(start*FPS), round(end*FPS)
        profile["shots"].append(dict(startFrame=a, frames=b-a, **color_stats(path)))
    if scan_text:
        try:
            for shot, box in zip(profile["shots"], text_zones(samples)):
                if box:
                    shot["textBox"] = box
        except ValueError as exc:
            print(exc, file=sys.stderr)
            profile["notes"].append("Text scan failed. Captions default to the lower third.")
    return profile


def allocate(shots, sources):
    """Prefer one source per shot. Split only if no source can cover it alone."""
    remaining = [round(s["duration"]*FPS) if s["kind"] == "video" else math.inf for s in sources]
    cursor, parts = 0, []
    for shot in shots:
        length, start = shot["frames"], shot["startFrame"]
        while length:
            order = [(cursor+i) % len(sources) for i in range(len(sources))]
            chosen = next((i for i in order if remaining[i] >= length), None)
            if chosen is None:
                chosen = max(order, key=lambda i: remaining[i])
            take = min(remaining[chosen], length)
            if not take:
                raise ValueError(f"Need more footage from {start/FPS:.2f}s. Add another video or still.")
            parts.append((chosen, start, take, shot))
            remaining[chosen] -= take
            cursor = (chosen+1) % len(sources)
            length -= take
            start += take
    # Leave gaps in longer source takes so consecutive excerpts have visible cuts.
    for i, src in enumerate(sources):
        src["gap"] = 0
        count = sum(j == i for j, *_ in parts)
        if count > 1 and src["kind"] == "video":
            src["gap"] = remaining[i]//(count-1)
    return parts


def titles(srt, shots, width, height):
    boxes = [s["textBox"] for s in shots if "textBox" in s]
    default = [statistics.median(c) for c in zip(*boxes)] if boxes else [.5, .7, .04]
    last = 0
    for i, (a, b, text) in enumerate(read_srt(srt)):
        if a < last or b > shots[-1]["startFrame"]+shots[-1]["frames"]:
            raise ValueError("Use non-overlapping SRT cues within the new timeline")
        shot = next(s for s in shots if s["startFrame"]+s["frames"] > a)
        x, y, h = shot.get("textBox", default)
        yield dict(id=f"caption-{i}", kind="text", track=1, at=a/FPS, duration=(b-a)/FPS,
                   x=min(.565, max(.435, x)), y=min(.88, max(.12, y)), text=text, caption=True,
                   fontSize=max(1, round(min(.092*width, .1*height, h*height*1.1))))
        last = b


def build(args):
    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("Select a new output directory")
    if not 0 < args.threshold <= 100:
        raise ValueError("Threshold must be above 0 and at most 100")
    ref = local(args.reference)
    if media_info(ref)["kind"] != "video":
        raise ValueError("Select a video reference")
    info = probe(ref)
    if not 1 <= round(info["duration"]*FPS) <= 86400*FPS:
        raise ValueError("Reference must last one frame to 24 hours")
    w, h = dimensions(info, args.size)
    if min(w, h) < 64 or max(w, h) > 4096:
        raise ValueError("Use --size with 64 to 4096 pixels per side")
    sources = []
    for path in dict.fromkeys(map(local, args.media)):
        src = media_info(path)
        if path.samefile(ref) or src["kind"] not in ("video", "image"):
            raise ValueError("Supply your own video clips or images separately from the reference")
        sources.append(dict(src, path=path, offset=0,
                            video=probe(path) if src["kind"] == "video" else None))
    bed = local(args.bed) if args.bed else None
    if bed and (bed.samefile(ref) or media_info(bed)["kind"] != "audio"):
        raise ValueError("Use a separate local audio track for --bed")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        work = Path(temp)
        result = work/"match"
        result.mkdir()
        profile = measure(ref, info, args.threshold, args.captions and not args.no_text_scan, work)
        shots = profile["shots"]
        parts = allocate(shots, sources)
        if len(parts) != len(shots):
            profile["notes"].append("Additional cuts were required to cover long reference shots")
        clips = []
        for i, (index, start, frames, shot) in enumerate(parts):
            src = sources[index]
            a, d = src["offset"]/FPS, frames/FPS
            if src["kind"] == "video":
                sample = work/f"source-{i}.jpg"
                grab(src["path"], src["video"], a, a+d, sample)
                src["offset"] += frames+src["gap"]
            else:
                sample = work/f"still-{index}.jpg"
                if not sample.exists():
                    run(["ffmpeg", "-v", "error", "-nostdin", "-n", "-protocol_whitelist", "file",
                         "-i", str(src["path"]), "-map", "0:V:0", "-frames:v", "1",
                         "-vf", "scale=96:96", str(sample)])
            clips.append(dict(id=f"match-{i}", kind=src["kind"], track=0, path=str(src["path"]),
                              at=start/FPS, offset=a, duration=d, fit=args.fit,
                              effect=look(shot, color_stats(sample)), volume=0 if args.mute else 1))
        if args.captions:
            clips.extend(titles(local(args.captions), shots, w, h))
        if bed:
            duration = round(info["duration"]*FPS)/FPS
            if media_info(bed)["duration"] < duration-1/FPS:
                raise ValueError("The supplied audio bed must cover the reference duration")
            shape_bed(bed, profile["audioDbHalfSeconds"], duration, work, result/"bed.wav")
            clips.append(dict(id="bed", kind="audio", track=2, path="bed.wav",
                              volume=.35, at=0, duration=duration))
        project = dict(version=2, name="Reference edit", width=w, height=h, fps=FPS, clips=clips)
        checked = validate(project, result)
        if bed:
            checked["clips"][-1]["path"] = str(out/"bed.wav")
        data = portable(checked, out)
        for name, value in (("project", data), ("style", profile)):
            (result/f"{name}.json").write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n",
                                               encoding="utf-8")
        out.mkdir()
        for path in result.iterdir():
            path.rename(out/path.name)
    for note in profile["notes"]:
        print(note, file=sys.stderr)
    print(out/"project.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("media", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True, help="Fresh folder for project and profile")
    parser.add_argument("--size", default="source", help="Reference size or e.g. 1080x1920")
    parser.add_argument("--fit", default="cover", choices=("cover", "contain"))
    parser.add_argument("--threshold", type=float, default=7, help="FFmpeg hard-cut threshold")
    parser.add_argument("--captions", type=Path, help="Your SRT timed to the new edit")
    parser.add_argument("--no-text-scan", action="store_true", help="Place subtitles in the lower third")
    parser.add_argument("--bed", type=Path, help="Apply the reference volume contour to your own audio")
    parser.add_argument("--mute", action="store_true", help="Mute audio on input videos")
    try:
        build(parser.parse_args())
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
