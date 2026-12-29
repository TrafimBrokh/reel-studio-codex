"""Non-destructive Reel Studio editor. Times in JSON are seconds. Quantization is 1/30 s."""
import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from captions import FPS, plate, read_srt, remap, timecode, track, write_srt

FF = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-n"]
ANALYZE = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats"]


def run(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode:
        raise ValueError(f"{cmd[0]} failed\n{proc.stderr[-1700:]}")
    return proc


def local(name):
    path = Path(name).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"Local file required: {name}")
    return path


def probe(path):
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", str(path)]).stdout)
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError(f"No video stream: {path}")
    rotation = next((s["rotation"] for s in video.get("side_data_list", []) if "rotation" in s), 0)
    w, h = video["width"], video["height"]
    if abs(rotation) % 180 == 90:
        w, h = h, w
    duration = float(video.get("duration") or info["format"].get("duration") or 0)
    if duration <= 0 or not math.isfinite(duration):
        raise ValueError(f"Cannot determine duration: {path}")
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    return dict(width=w, height=h, duration=duration, codec=video["codec_name"],
                audio=audio["codec_name"] if audio else None, index=video["index"],
                audio_duration=float(audio.get("duration", 0)) if audio else 0)


def silent_ranges(source, db, gap):
    # Based on Reel Studio silences.py. Align detection with the same audio clock as rendering.
    result = run(ANALYZE + ["-i", str(source), "-map", "0:a:0", "-af",
                  f"aresample=48000:async=1:first_pts=0,silencedetect=noise={db}dB:d={gap}",
                  "-f", "null", "-"])
    starts = re.findall(r"silence_start:\s*([0-9.e+-]+)", result.stderr)
    ends = re.findall(r"silence_end:\s*([0-9.e+-]+)", result.stderr)
    if len(starts) != len(ends):
        raise ValueError("Incomplete silence detection. Inspect the audio before trimming.")
    return [(float(a), float(b)) for a, b in zip(starts, ends)]


def kept(gaps, duration, pad):
    result, start = [], 0
    for a, b in gaps:
        if a-start > 0.5/FPS and a < duration:
            result.append([max(0, start-pad), min(a+pad, duration)])
        start = min(b, duration)
    if start < duration - 1/FPS:
        result.append([max(0, start-pad), duration])
    if not result:
        return [[0, duration]]
    return [[round(a, 6), round(b, 6)] for a, b in result if b > a]


def plan(args):
    src = local(args.video)
    info = probe(src)
    if not (-100 <= args.db < 0 and 0 <= args.pad*2 < args.gap <= 60):
        raise ValueError("Use -100 <= db < 0, and 0 <= 2 * pad < gap <= 60")
    trim = bool(info["audio"] and not args.no_cut)
    gaps = silent_ranges(src, args.db, args.gap) if trim else []
    length = info["duration"]
    keep = kept(gaps, length, args.pad)
    if gaps and keep == [[0, length]]:
        print("No reliable speech interval. Retaining full clip.", file=sys.stderr)
    data = {"source": str(src), "media": info, "keep": keep, "inserts": [],
            "detection": {"enabled": trim, "db": args.db, "gap": args.gap, "pad": args.pad,
                          "silent_ranges": gaps}}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(args.out.resolve(), f"({length:.2f}s -> {sum(b-a for a,b in keep):.2f}s)")


def spans_for(data, duration):
    spans = []
    end = max(1, round(duration*FPS))
    for start, stop in data["keep"]:
        a, b = round(start*FPS), round(stop*FPS)
        if not (0 <= a < b <= end) or (spans and spans[-1][1] > a):
            raise ValueError(f"Check keep range {start}..{stop}. Use ordered, non-overlapping spans.")
        spans.append((a, b))
    if not spans:
        raise ValueError("Select at least one source interval")
    return spans


def dimensions(info, size):
    if size == "source":
        return info["width"]//2*2, info["height"]//2*2
    if not re.fullmatch(r"\d+x\d+", size):
        raise ValueError("Use --size source or e.g. --size 1080x1920")
    w, h = map(int, size.split("x"))
    if any(n % 2 or not (64 <= n <= 8192) for n in (w, h)):
        raise ValueError("Choose even dimensions from 64 to 8192")
    return w, h


def resize(w, h, fit):
    if fit == "cover":
        return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")


def build(args, data, src, info, spans, work):
    w, h = dimensions(info, args.size)
    total = sum(b-a for a, b in spans)
    duration = total/FPS
    # Fixed 1600-sample groups pair one-to-one with 30 fps frames. Select the same
    # groups in both streams, avoiding drift and a full set of decoders per cut.
    choose = "+".join(f"between(n,{a},{b-1})" for a, b in spans)
    vf = (f"[0:{info['index']}]fps={FPS}:start_time=0,tpad=stop_mode=clone:stop=1,"
          f"select='{choose}',setpts=N/({FPS}*TB),{resize(w,h,args.fit)}[v0]")
    filters, inputs = [vf], ["-i", str(src)]
    video, audio = "v0", None
    if info["audio"]:
        filters.append("[0:a:0]aresample=48000:async=1:first_pts=0,"
                       f"apad=whole_len={spans[-1][1]*1600},asetnsamples=n=1600,"
                       f"aselect='{choose}',asetpts=N/SR/TB[voice]")
        audio = "voice"
    lines = ["# Reel Studio", "", f"Source — {src.name}",
             f"Export — {w}×{h}, {FPS} fps, {duration:.3f} s, {args.fit}", "",
             "| Source | Export |", "| --- | --- |"]
    cursor = 0
    for a, b in spans:
        lines.append(f"| {timecode(a)} – {timecode(b)} | {timecode(cursor)} – {timecode(cursor+b-a)} |")
        cursor += b-a
    lines.append("")
    index = 0
    for clip in data.get("inserts", []):
        path = local(args.plan.resolve().parent / clip["path"])
        start, length = round(FPS*clip["at"]), round(FPS*clip["duration"])
        offset = float(clip.get("offset", 0))
        if not (start >= 0 and length > 0 and start+length <= total and 0 <= offset < 1e6):
            raise ValueError(f"Insert outside export: {clip}")
        index += 1
        if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            inputs += ["-loop", "1", "-framerate", str(FPS)]
        else:
            if offset+length/FPS > probe(path)["duration"]+1/FPS:
                raise ValueError(f"Insert too short: {path}")
            inputs += ["-ss", str(offset)]
        inputs += ["-t", str(length/FPS), "-i", str(path)]
        filters += [f"[{index}:v:0]fps={FPS},{resize(w,h,'cover')},"
                    f"setpts=PTS-STARTPTS+{start}/{FPS}/TB[insert{index}]",
                    f"[{video}][insert{index}]overlay=eof_action=pass:repeatlast=0:"
                    f"enable='between(n,{start},{start+length-1})'[v{index}]"]
        video = f"v{index}"
        lines.append(f"- Muted insert {path.name} from {offset:.3f}s at {start/FPS:.3f}s for {length/FPS:.3f}s")
    subtitle_file = args.captions or args.final_captions
    if subtitle_file:
        events = remap(read_srt(local(subtitle_file)), spans if args.captions else [(0, total)])
        write_srt(events, work/"captions.srt")
        lines.append(f"- {len(events)} caption cues from {subtitle_file.name}, "
                     + ("SRT only" if args.sidecar_only else "burned in and SRT"))
        if not args.sidecar_only:
            index += 1
            text = track(events, w, h, total, work, args.font)
            inputs += ["-f", "concat", "-safe", "0", "-i", str(text)]
            filters += [f"[{index}:v]fps={FPS},format=rgba[text]",
                        f"[{video}][text]overlay=eof_action=pass:repeatlast=0[captioned]"]
            video = "captioned"
    if args.music:
        path = local(args.music)
        if not (-80 <= args.music_db <= 0):
            raise ValueError("Choose a music gain in dB from -80 to 0")
        index += 1
        inputs += ["-stream_loop", "-1", "-t", str(duration), "-i", str(path)]
        filters.append(f"[{index}:a:0]aresample=48000,volume={args.music_db}dB,"
                       f"afade=t=out:st={max(duration-.45,0)}:d={min(.45,duration)}[bed]")
        if audio:
            filters.append("[voice][bed]amix=inputs=2:duration=first:normalize=0,"
                           "alimiter=limit=0.96:latency=1:level=0[mixed]")
        audio = "mixed" if audio else "bed"
        lines.append(f"- Music {path.name} at {args.music_db} dB")
    output = work/"export.mp4"
    cmd = FF + inputs + ["-filter_complex", ";".join(filters), "-map", f"[{video}]"]
    if audio:
        cmd += ["-map", f"[{audio}]", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-map_metadata", "-1", "-t", str(duration), "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "18",
            "-movflags", "+faststart", str(output)]
    run(cmd)
    check = probe(output)
    if ((check["width"], check["height"]) != (w, h) or
            abs(check["duration"] - duration) > .05 or
            (audio and abs(check["audio_duration"] - duration) > .08)):
        raise ValueError(f"Unexpected export timing or format: {check}")
    (work/"build.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    (work/"plan.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    return check


def render(args):
    data = json.loads(local(args.plan).read_text(encoding="utf-8"))
    src = local(args.plan.resolve().parent / data["source"])
    info = probe(src)
    if "media" in data and data["media"] != info:
        raise ValueError("Source media changed. Recreate the plan before exporting.")
    spans = spans_for(data, info["duration"])
    data["source"] = str(src)
    for clip in data.get("inserts", []):
        clip["path"] = str(local(args.plan.resolve().parent / clip["path"]))
    out = args.out.resolve()
    if out.exists():
        raise ValueError(f"Choose a new export directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        work = Path(temp)
        check = build(args, data, src, info, spans, work)
        out.mkdir()
        for filename in ("export.mp4", "build.md", "captions.srt", "plan.json"):
            if (work/filename).is_file():
                (work/filename).rename(out/filename)
    print(out/"export.mp4", json.dumps(check))


def cover(args):
    src = local(args.video)
    info = probe(src)
    w, h = dimensions(info, args.size)
    out = args.out.resolve()
    if out.exists() or out.suffix.lower() != ".png" or not 0 <= args.at < info["duration"]:
        raise ValueError("Choose a new .png output and a valid timestamp in seconds")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        layer = Path(temp)/"title.png"
        plate(args.title, w, h, layer, args.font, cover=True)
        run(FF + ["-ss", str(args.at), "-i", str(src), "-i", str(layer),
                  "-filter_complex", f"[0:{info['index']}]{resize(w,h,args.fit)}[base];"
                  "[base][1:v]overlay=format=auto,format=rgb24[cover]",
                  "-map", "[cover]", "-frames:v", "1", str(out)])
    if not out.is_file() or not out.stat().st_size:
        raise ValueError("No frame found at that time")
    print(out)


def review(args):
    src = local(args.video)
    info = probe(src)
    duration = info["duration"]
    cmd = ANALYZE + ["-xerror", "-i", str(src), "-map", f"0:{info['index']}", "-map", "0:a:0?",
                     "-vf", "blackdetect=d=0.25:pix_th=0.06"]
    if info["audio"]:
        cmd += ["-af", "silencedetect=noise=-38dB:d=0.55,volumedetect"]
    log = run(cmd + ["-f", "null", "-"]).stderr
    notes = [line.split("] ")[-1] for line in log.splitlines()
             if re.search(r"(black_start:|silence_(start|end):|(?:max|mean)_volume:)", line)]
    info["analysis"] = notes
    times = {round(min(.25*i, duration*.9), 3) for i in range(17) if .25*i < duration}
    times.update(round(duration*i/13, 3) for i in range(1, 13))
    if args.plan:
        # Rendered plans use a fixed frame clock. Merge samples on that clock
        # before converting to seconds, including the last frame of the export.
        data = json.loads(local(args.plan).read_text(encoding="utf-8"))
        fps = data.get("fps", FPS) if data.get("version") == 2 else FPS
        if type(fps) is not int or fps not in (24, 25, 30, 50, 60):
            raise ValueError("Invalid project frame rate")
        last = max(0, round(duration*fps)-1)
        indices = {round(t*fps) for t in times}
        indices.add(last)
        if data.get("version") == 2:
            # Review uses only output times. Original media can be offline.
            overlays = data["clips"]
        else:
            cursor = 0
            for start, end in data["keep"][:-1]:
                cursor += round(end*fps)-round(start*fps)
                indices.update((cursor-1, cursor, cursor+1))
            overlays = data.get("inserts", [])
        for clip in overlays:
            first = round(clip["at"]*fps)
            after = first + round(clip["duration"]*fps)
            indices.update((first-1, first, after-1, after))
            for key in clip.get("keyframes", []):
                indices.add(min(after-1, first+round(key["t"]*fps)))
        times = {max(0, min(index, last))/fps for index in indices}
    else:
        last_time = max(0, duration-1/FPS)
        times = {min(t, last_time) for t in times} | {last_time}
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    frames = []
    for i, t in enumerate(sorted(times)):
        target = out/f"{i:03}.jpg"
        # FFmpeg seeks to the first frame at or after -ss. Rounding up by
        # even one microsecond can skip the frame just before a cut.
        # WebM can quantize presentation timestamps down to a millisecond.
        margin = .001 if args.plan and src.suffix.lower() == ".webm" else 0
        seek = f"{max(0, math.floor((t-margin)*1_000_000))}us"
        run(FF + ["-ss", seek, "-i", str(src), "-frames:v", "1",
                  "-vf", "scale=360:-2", "-q:v", "2", str(target)])
        if target.is_file():
            frames.append({"seconds": t, "file": target.name})
    if not frames:
        raise ValueError("Could not extract review frames")
    info["frames"] = frames
    (out/"review.json").write_text(json.dumps(info, indent=2)+"\n", encoding="utf-8")
    print(out/"review.json", f"({len(frames)} frames)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    p = modes.add_parser("plan", help="Detect pauses and propose an editable JSON timeline")
    p.add_argument("video", type=Path)
    p.add_argument("--db", type=float, default=-35)
    p.add_argument("--gap", type=float, default=.5)
    p.add_argument("--pad", type=float, default=.10)
    p.add_argument("--no-cut", action="store_true")
    p.set_defaults(func=plan)

    r = modes.add_parser("render", help="Export a JSON timeline to a fresh folder")
    r.add_argument("plan", type=Path)
    subs = r.add_mutually_exclusive_group()
    subs.add_argument("--captions", type=Path, help="SRT timed to source")
    subs.add_argument("--final-captions", type=Path, help="SRT timed to export")
    r.add_argument("--sidecar-only", action="store_true", help="Write synced SRT without burning it in")
    r.add_argument("--music", type=Path, help="Local user-provided track")
    r.add_argument("--music-db", type=float, default=-22)
    r.set_defaults(func=render)

    c = modes.add_parser("cover", help="Extract a clean frame with optional series title")
    c.add_argument("video", type=Path)
    c.add_argument("--at", type=float, required=True)
    c.add_argument("--title", default="")
    c.set_defaults(func=cover)
    for mode in (c, r):
        mode.add_argument("--size", default="source", help="source or dimensions e.g. 1080x1920")
        mode.add_argument("--fit", default="contain", choices=["contain", "cover"])
        mode.add_argument("--font", type=Path)
    v = modes.add_parser("review", help="Decode, measure audio, inspect black frames and sample cut points")
    v.add_argument("video", type=Path)
    v.add_argument("--plan", type=Path, help="Sample edits using plan.json or a v2 project.json")
    v.set_defaults(func=review)
    for mode in (p, r, c, v):
        mode.add_argument("--out", "-o", type=Path, required=True)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, ImportError, KeyError, TypeError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
