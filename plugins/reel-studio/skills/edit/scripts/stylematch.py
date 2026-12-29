"""Blend rhythm and visual style from local reference videos and apply them to a new local media selection."""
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
from bisect import bisect_left, bisect_right
from pathlib import Path

from PIL import Image, ImageStat

from captions import FPS, read_srt
from project import FRAME_RATES, media_info, portable, validate
from reel import dimensions, local, probe, run
from scenes import cuts, grab

ATTRIBUTES = ("pacing", "color", "text", "audio")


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


def weights_for(args, count):
    """Normalize once per attribute, preserving the reference order."""
    def parse(value, name):
        try:
            values = [float(v) for v in value.split(",")]
            if (len(values) != count or any(v < 0 for v in values)
                    or not 0 < sum(values) < math.inf):
                raise ValueError
        except ValueError:
            raise ValueError(f"--{name} needs {count} finite nonnegative numbers separated by commas "
                             "with at least one positive weight") from None
        total = sum(values)
        return [v/total for v in values]

    base = parse(args.weights, "weights") if args.weights is not None else [1/count]*count
    weights = {}
    for key in ATTRIBUTES:
        value = getattr(args, key+"_weights")
        weights[key] = base if value is None else parse(value, key+"-weights")
    return weights


def text_color(path, box):
    """Estimate light subtitle ink from the brightest pixels inside a Vision line."""
    x, y, h, w = box
    with Image.open(path) as frame:
        line = frame.crop((int((x-w/2)*frame.width), int((y-h/2)*frame.height),
                           math.ceil((x+w/2)*frame.width), math.ceil((y+h/2)*frame.height)))
        line = line.convert("RGB")
        line.thumbnail((400, 80))
        luma = line.convert("L")
        remaining = max(1, line.width*line.height//8)
        counts = luma.histogram()
        for cutoff in range(255, -1, -1):
            remaining -= counts[cutoff]
            if remaining <= 0:
                break
        if cutoff < 110:
            return [255]*3
        mask = luma.point(lambda p: 255 if p >= cutoff else 0)
        return [round(v) for v in ImageStat.Stat(line, mask).mean]


def scan(samples, notes):
    """Batch all references together so Swift starts just once."""
    if not samples:
        return
    try:
        boxes = text_zones(list(samples))
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        notes.append("Text scan failed. Captions default to the lower third.")
        return
    for (path, records), box in zip(samples.items(), boxes):
        if box:
            color = text_color(path, box)
            for record in records:
                record.update(textBox=box[:3], textRGB=color)


def measure(src, info, threshold, work, fps, cues, samples):
    seconds = info["duration"]
    total = round(seconds*fps)
    # Keep rapid cuts down to a single output frame, collapsing duplicate boundaries.
    changes = {round(t*fps): t for t in cuts(src, info, threshold) if 0 < round(t*fps) < total}
    edges = [0] + sorted(changes.values()) + [seconds]
    shots, cue_styles = [], []
    midpoints = []
    for i, (start, end) in enumerate(zip(edges, edges[1:])):
        a, b = round(start*fps), round(end*fps)
        path = work/f"sample-{i}.jpg"
        # Seeking halfway through a one-frame shot can land on the next shot.
        at = grab(src, info, start, start if b-a == 1 else end, path)
        shots.append(dict(startFrame=a, frames=b-a, **color_stats(path)))
        if cues:
            samples[path] = [shots[-1]]
            midpoints.append((at, path))

    # Look inside each supplied subtitle cue even when it falls between shot midpoints.
    times = [t for t, _ in midpoints]
    for i, (start, end) in enumerate(cues):
        a, b = start*seconds, end*seconds
        center = (a+b)/2
        index = bisect_left(times, center)
        inside = [(abs(times[j]-center), j) for j in (index-1, index)
                  if 0 <= j < len(times) and a <= times[j] < b]
        cue_styles.append({})
        if inside:
            path = midpoints[min(inside)[1]][1]
        else:
            path = work/f"cue-{i}.jpg"
            try:
                grab(src, info, a, b, path)
            except ValueError as exc:
                # A cue projected onto a much shorter source can follow its final frame.
                if str(exc).startswith("No frame at "):
                    continue
                raise
        samples.setdefault(path, []).append(cue_styles[-1])

    db = levels(src) if info["audio"] else []
    count = math.ceil(total*2/fps)
    if db:
        db = db[:count] + [-80]*(count-len(db))
    return dict(frames=total, shots=shots, cues=cue_styles, audio=db)


def mean(values, weights):
    return sum(v*w for v, w in zip(values, weights))/sum(weights)


def rhythm(profiles, weights):
    """Interpolate cut positions at equal fractions of each reference's shot count."""
    total = profiles[0]["frames"]
    counts = [len(p["shots"]) for p in profiles]
    count = min(total, math.floor(mean(counts, weights)+.5))
    edges = [0]
    for i in range(1, count):
        positions = []
        for p, n in zip(profiles, counts):
            j, fraction = divmod(i*n, count)
            shot = p["shots"][j]
            positions.append((shot["startFrame"] + shot["frames"]*fraction/count)/p["frames"])
        frame = round(total*mean(positions, weights))
        edges.append(min(total-(count-i), max(edges[-1]+1, frame)))
    return edges + [total]


def combine_text(records, weights):
    used = [(r, w) for r, w in zip(records, weights) if w and "textBox" in r]
    if not used:
        return {}
    rows, selected = zip(*used)
    box = [round(mean(c, selected), 4) for c in zip(*(r["textBox"] for r in rows))]
    color = [round(mean(c, selected)) for c in zip(*(r["textRGB"] for r in rows))]
    return dict(textBox=box, textRGB=color)


def audio_curve(profiles, weights, fps):
    """Align the half-second windows to relative video time, ignoring absent audio."""
    selected = [(p, w) for p, w in zip(profiles, weights)
                if w and p["audio"] and max(p["audio"]) >= -75]
    if not selected:
        return []
    total = profiles[0]["frames"]
    rows, active = zip(*selected)
    out = []
    for i in range(math.ceil(total*2/fps)):
        values = []
        for p in rows:
            db = p["audio"]
            pos = max(0, min(len(db)-1, (i+.5)*p["frames"]/total-.5))
            left = int(pos)
            values.append(db[left]+(db[min(left+1, len(db)-1)]-db[left])*(pos-left))
        out.append(round(mean(values, active), 2))
    return out


def blend(profiles, weights, fps):
    total = profiles[0]["frames"]
    edges = rhythm(profiles, weights["pacing"])
    shots = []
    starts = [[s["startFrame"] for s in p["shots"]] for p in profiles]
    for a, b in zip(edges, edges[1:]):
        position = (a+b)/(2*total)
        records = [p["shots"][bisect_right(times, position*p["frames"])-1]
                   for p, times in zip(profiles, starts)]
        shot = dict(startFrame=a, frames=b-a, **combine_text(records, weights["text"]))
        for key in ("warmth", "saturation"):
            shot[key] = round(mean([r[key] for r in records], weights["color"]), 2)
        shots.append(shot)
    styles = [combine_text(group, weights["text"]) for group in zip(*(p["cues"] for p in profiles))]
    return dict(fps=fps, shots=shots, captionStyles=styles, weights=weights,
                references=[dict(frames=p["frames"], shots=len(p["shots"]),
                                 audible=bool(p["audio"]) and max(p["audio"]) >= -75)
                            for p in profiles],
                audioDbHalfSeconds=audio_curve(profiles, weights["audio"], fps), notes=[])


def allocate(shots, sources, fps=FPS):
    """Prefer one source per shot. Split only if no source can cover it alone."""
    remaining = [round(s["duration"]*fps) if s["kind"] == "video" else math.inf for s in sources]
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
                raise ValueError(f"Need more footage from {start/fps:.2f}s. Add another video or still.")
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


def titles(srt, shots, width, height, fps=FPS, styles=None):
    boxes = [s["textBox"] for s in shots if "textBox" in s]
    default = [statistics.median(c) for c in zip(*boxes)] if boxes else [.5, .7, .04]
    last = index = 0
    for i, (a, b, text) in enumerate(read_srt(srt, fps)):
        if a < last or b > shots[-1]["startFrame"]+shots[-1]["frames"]:
            raise ValueError("Use non-overlapping SRT cues within the new timeline")
        while shots[index]["startFrame"]+shots[index]["frames"] <= a:
            index += 1
        shot = shots[index]
        style = (styles[i] if styles else None) or shot
        x, y, h = style.get("textBox", default)
        ink = style.get("textRGB", [255]*3)
        yield dict(id=f"caption-{i}", kind="text", track=1, at=a/fps, duration=(b-a)/fps,
                   x=min(.565, max(.435, x)), y=min(.88, max(.12, y)), text=text, caption=True,
                   color="#"+"".join(f"{channel:02X}" for channel in ink),
                   fontSize=max(1, round(min(.092*width, .1*height, h*height*1.1))))
        last = b


def build(args):
    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("Select a new output directory")
    if not 0 < args.threshold <= 100:
        raise ValueError("Threshold must be above 0 and at most 100")
    fps = args.fps
    refs = [local(path) for path in [args.reference]+args.ref]
    weights = weights_for(args, len(refs))
    infos = []
    for i, ref in enumerate(refs):
        if any(ref.samefile(other) for other in refs[:i]):
            raise ValueError("Choose distinct reference videos. Use --weights for extra influence.")
        if media_info(ref)["kind"] != "video":
            raise ValueError("Select a video reference")
        info = probe(ref)
        if not 1 <= round(info["duration"]*fps) <= 86400*fps:
            raise ValueError("Reference must last one frame to 24 hours")
        infos.append(info)
    total = round(infos[0]["duration"]*fps)
    w, h = dimensions(infos[0], args.size)
    cues = []
    if args.captions:
        last = 0
        for a, b, _ in read_srt(local(args.captions), fps):
            if a < last or b > total:
                raise ValueError("Use non-overlapping SRT cues within the new timeline")
            if not args.no_text_scan:
                cues.append((a/total, b/total))
            last = b
    if min(w, h) < 64 or max(w, h) > 4096:
        raise ValueError("Use --size with 64 to 4096 pixels per side")
    sources = []
    for path in dict.fromkeys(map(local, args.media)):
        src = media_info(path)
        if any(path.samefile(ref) for ref in refs) or src["kind"] not in ("video", "image"):
            raise ValueError("Supply your own video clips or images separately from the reference")
        sources.append(dict(src, path=path, offset=0,
                            video=probe(path) if src["kind"] == "video" else None))
    bed = local(args.bed) if args.bed else None
    if bed and (any(bed.samefile(ref) for ref in refs) or media_info(bed)["kind"] != "audio"):
        raise ValueError("Use a separate local audio track for --bed")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        work = Path(temp)
        result = work/"match"
        result.mkdir()
        profiles, samples, notes = [], {}, []
        for i, (ref, info) in enumerate(zip(refs, infos)):
            folder = work/f"reference-{i}"
            folder.mkdir()
            scan_cues = cues if weights["text"][i] else []
            measured = measure(ref, info, args.threshold, folder, fps, scan_cues, samples)
            if not scan_cues:
                measured["cues"] = [{} for _ in cues]
            profiles.append(measured)
        scan(samples, notes)
        profile = blend(profiles, weights, fps)
        profile["notes"].extend(notes)
        if cues and not notes and not any(profile["captionStyles"]) and not any(
                "textBox" in shot for shot in profile["shots"]):
            profile["notes"].append("No prominent text detected. Captions default to the lower third.")
        shots = profile["shots"]
        parts = allocate(shots, sources, fps)
        if len(parts) != len(shots):
            profile["notes"].append("Additional cuts were required to cover long reference shots")
        clips = []
        for i, (index, start, frames, shot) in enumerate(parts):
            src = sources[index]
            a, d = src["offset"]/fps, frames/fps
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
                              at=start/fps, offset=a, duration=d, fit=args.fit,
                              effect=look(shot, color_stats(sample)), volume=0 if args.mute else 1))
        if args.captions:
            clips.extend(titles(local(args.captions), shots, w, h, fps, profile["captionStyles"]))
        if bed:
            duration = total/fps
            if media_info(bed)["duration"] < duration-1/fps:
                raise ValueError("The supplied audio bed must cover the reference duration")
            shape_bed(bed, profile["audioDbHalfSeconds"], duration, work, result/"bed.wav")
            clips.append(dict(id="bed", kind="audio", track=2, path="bed.wav",
                              volume=.35, at=0, duration=duration))
        project = dict(version=2, name="Reference edit", width=w, height=h, fps=fps, clips=clips)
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
    parser.add_argument("--ref", action="append", type=Path, default=[], help="Additional reference, repeatable")
    parser.add_argument("--weights", help="Relative weights in reference order, e.g. 2,1,1")
    for key in ATTRIBUTES:
        parser.add_argument(f"--{key}-weights", help=f"Override the {key} weight vector")
    parser.add_argument("--fps", type=int, choices=FRAME_RATES, default=FPS)
    parser.add_argument("--out", type=Path, required=True, help="Fresh folder for project and profile")
    parser.add_argument("--size", default="source", help="Reference size or e.g. 1080x1920")
    parser.add_argument("--fit", default="cover", choices=("cover", "contain"))
    parser.add_argument("--threshold", type=float, default=7, help="FFmpeg hard-cut threshold")
    parser.add_argument("--captions", type=Path, help="Your SRT timed to the new edit")
    parser.add_argument("--no-text-scan", action="store_true", help="Place subtitles in the lower third")
    parser.add_argument("--bed", type=Path, help="Apply the reference volume contour to your own audio")
    parser.add_argument("--mute", action="store_true", help="Mute audio on input videos")
    try:
        build(parser.parse_intermixed_args())
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
