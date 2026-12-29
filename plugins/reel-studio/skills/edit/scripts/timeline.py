"""Render a Reel Studio v2 project and verify stream timing before delivery."""
import argparse
import json
import tempfile
from pathlib import Path

from captions import FPS, timecode, write_srt
from compositor import render_video
from mix import HZ, mix, volume_filter
from tracks import bus
from project import FRAME_RATES, frames, integer, media_info, number, portable, validate
from reel import FF, dimensions, probe, run


# Local starting points. Explicit dimensions and bitrates override preset values.
EXPORT_PRESETS = {
    "reels": dict(size="1080x1920", video_kbps=10000, audio_kbps=192),
    "shorts": dict(size="1080x1920", video_kbps=12000, audio_kbps=192),
    "tiktok": dict(size="1080x1920", video_kbps=8000, audio_kbps=160),
    "youtube": dict(size="1920x1080", video_kbps=12000, audio_kbps=256),
    "preview": dict(size="source", video_kbps=1800, audio_kbps=96),
    "master": dict(size="source", video_kbps=24000, audio_kbps=320),
}


def export_options(options):
    """Whitelist editor input before starting an asynchronous render."""
    fields = {"start", "end", "fmt", "fps", "size", "duck", "preset", "video_kbps", "audio_kbps"}
    if not isinstance(options, dict) or set(options) - fields:
        raise ValueError("Unknown export options")
    if "preset" in options:
        name = options["preset"]
        if not isinstance(name, str) or name not in EXPORT_PRESETS:
            raise ValueError("Unknown export preset")
        options = {**EXPORT_PRESETS[name], **options}
        del options["preset"]
    if "video_kbps" in options:
        integer(options["video_kbps"], 100, 100000, "video bitrate in kbps")
    if "audio_kbps" in options:
        integer(options["audio_kbps"], 32, 320, "audio bitrate in kbps")
    for field in ("start", "end"):
        if field in options:
            number(options[field], 0, 172800, field)
    if "end" in options and options["end"] <= options.get("start", 0):
        raise ValueError("Select an end after the start")
    if options.get("fmt", "mp4") not in ("mp4", "webm"):
        raise ValueError("Format must be mp4 or webm")
    if "fps" in options and (type(options["fps"]) is not int or options["fps"] not in FRAME_RATES):
        raise ValueError(f"Choose an integer fps from {FRAME_RATES}")
    if type(options.get("duck", False)) is not bool:
        raise ValueError("Ducking must be a boolean")
    if "size" in options and options["size"] != "source":
        size = options["size"]
        if not isinstance(size, str) or len(size) > 16 or max(dimensions({}, size)) > 4096:
            raise ValueError("Choose dimensions up to 4096 pixels per side")
    return dict(options)


def export_window(data, start=None, end=None):
    """Return a half-open interval of frames on the validated output grid."""
    fps = data["fps"]
    total = max(round((c["at"] + c["duration"]) * fps) for c in data["clips"])
    bounds = export_options({k: v for k, v in (("start", start), ("end", end)) if v is not None})
    first = round(frames(bounds.get("start", 0), fps) * fps)
    stop = round(frames(bounds.get("end", total / fps), fps) * fps)
    if not 0 <= first < stop <= total:
        raise ValueError("Select at least one frame within the timeline")
    return first, stop


def estimate(project, root, **options):
    """Estimate payload bytes from the target rates and exact number of frames."""
    settings = export_options(options)
    if "video_kbps" not in settings:
        raise ValueError("Estimation requires --preset or --video-kbps")
    data = validate(project, root, fps=settings.get("fps"))
    first, stop = export_window(data, settings.get("start"), settings.get("end"))
    seconds = (stop - first) / data["fps"]
    audio = any(c["kind"] in ("audio", "video") and volume_filter(c) is not None
                and media_info(Path(c["path"]))["audio"]
                for c in bus(data)["clips"])
    sound = settings.get("audio_kbps", 192) if audio else 0
    video = settings["video_kbps"]
    width, height = dimensions(data, settings.get("size", "source"))
    return dict(frames=stop-first, seconds=seconds, fps=data["fps"], width=width, height=height,
                format=settings.get("fmt", "mp4"), video_kbps=video, audio_kbps=sound,
                estimated_bytes=round((video + sound) * 125 * seconds))


def outputs(project, work, destination, duck, window=None):
    fps = project.get("fps", FPS)
    p = portable(project, destination)
    (work/"project.json").write_text(json.dumps(p, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    lines = ["# "+project["name"], "", f"{p['width']} × {p['height']} · {fps} fps",
             "", "| Track | Clip | Start | End | Rate | Gain |", "| --- | --- | --- | --- | --- | --- |"]
    if window:
        first, stop = window
        lines[2:2] = [f"Exported source frames [{first}, {stop}). Times below start at zero.",
                      "project.json retains the full editable timeline."]
    cues = []
    for c in sorted(bus(p)["clips"], key=lambda item:(item["at"],item["track"])):
        start = round(c["at"]*fps)
        end = start+round(c["duration"]*fps)
        if window:
            start, end = max(start, first) - first, min(end, stop) - first
            if end <= start:
                continue
        name = c["id"].replace("|", r"\|").replace("\n", " ")
        lines.append(f"| {c['track']} | {name} | {timecode(start, fps)} | {timecode(end, fps)} "
                     f"| {c['speed']}× | {c['volume']} |")
        if c.get("caption"):
            cues.append((start, end, c["text"]))
    if cues:
        write_srt(cues, work/"captions.srt", fps)
    markers = sorted(p.get("markers", []), key=lambda m: m["at"])
    if window:
        markers = [m for m in markers if first <= round(m["at"] * fps) < stop]
    if markers:
        lines += ["", "## Markers", ""]
        for marker in markers:
            frame = round(marker["at"] * fps) - (first if window else 0)
            label = " ".join(marker["label"].splitlines())
            lines.append(f"- {timecode(frame, fps)} · {label}")
    if duck:
        lines += ["", "Dialogue ducking enabled for separate audio tracks."]
    (work/"build.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


def render(project, root, output, size=None, fmt="mp4", progress=None, duck=False, fps=None,
           start=None, end=None, video_kbps=None, audio_kbps=None, preset=None):
    output = Path(output).expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a fresh output directory: {output}")
    supplied = dict(size=size, fmt=fmt, fps=fps, duck=duck, start=start, end=end,
                    video_kbps=video_kbps, audio_kbps=audio_kbps, preset=preset)
    settings = export_options({k: v for k, v in supplied.items() if v is not None})
    video_kbps = settings.get("video_kbps")
    audio_kbps = settings.get("audio_kbps", 192)
    size = settings.get("size")
    data = validate(project, root, fps=fps)
    if size and size != "source":
        w,h = dimensions(data, size)
        ratio = min(w/data["width"], h/data["height"])
        for c in data["clips"]:
            if c["kind"] == "text":
                c["fontSize"] = min(1200,max(1,round(c["fontSize"]*ratio)))
        data.update(width=w, height=h)
    first, stop = export_window(data, start, end)
    window = (first, stop) if start is not None or end is not None else None
    fps = data["fps"]
    duration = (stop - first) / fps
    notify = progress or (lambda value: None)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        silent, sound = work/"layers.mp4", work/"audio.wav"
        final = work/("export."+fmt)
        notify(.01)
        playback = bus(data)
        audio = mix(playback, sound, duck)
        notify(.08)
        render_video(playback, silent, lambda v: notify(.08+.78*v))
        cmd = FF + ["-i", str(silent)]
        if audio:
            cmd += ["-i", str(sound), "-map", "0:v:0", "-map", "1:a:0", "-c:a",
                    "aac" if fmt == "mp4" else "libopus", "-b:a", f"{audio_kbps}k"]
        if window:
            # Trim after compositing and mixing so keyframes, clip speeds, fades and
            # sidechain dynamics are evaluated in the original timeline context.
            cmd += ["-vf", f"trim=start_frame={first}:end_frame={stop},setpts=PTS-STARTPTS"]
            if audio:
                a, b = first * HZ // fps, stop * HZ // fps
                cmd += ["-af", f"atrim=start_sample={a}:end_sample={b},asetpts=PTS-STARTPTS"]
        if fmt == "mp4":
            if video_kbps:
                cmd += ["-c:v", "libx264", "-b:v", f"{video_kbps}k"]
            elif window:
                cmd += ["-c:v", "libx264", "-crf", "17"]
            else:
                cmd += ["-c:v", "copy"]
            cmd += ["-movflags", "+faststart"]
        else:
            cmd += ["-c:v", "libvpx-vp9", "-row-mt", "1", "-cpu-used", "4"]
            cmd += ["-b:v", f"{video_kbps}k"] if video_kbps else ["-b:v", "0", "-crf", "25"]
        run(cmd + ["-map_metadata", "-1", str(final)])
        notify(.95)
        check = probe(final)
        if (check["width"] != data["width"] or check["height"] != data["height"]
                or abs(check["duration"]-duration) > .05 or bool(check["audio"]) != audio
                or (check["audio_duration"] and abs(check["audio_duration"]-duration) > .06)):
            raise ValueError(f"Unexpected output streams: {check}")
        run(FF + ["-xerror","-i",str(final),"-f","null","-"])
        outputs(data, work, output.resolve(), duck, window)
        output.mkdir()
        for file in (final, work/"captions.srt", work/"build.md", work/"project.json"):
            if file.is_file():
                file.rename(output/file.name)
    notify(1)
    return output/final.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    for mode in ("render", "estimate", "check"):
        sub = modes.add_parser(mode)
        sub.add_argument("project", type=Path)
        sub.add_argument("--fps", type=int, choices=FRAME_RATES, help="Override the project frame rate")
        if mode == "render":
            sub.add_argument("--out", "-o", required=True, type=Path)
        if mode in ("render", "estimate"):
            sub.add_argument("--preset", choices=tuple(EXPORT_PRESETS))
            sub.add_argument("--video-kbps", type=int, help="Target video rate, 100 to 100000 kbps")
            sub.add_argument("--audio-kbps", type=int, help="Target audio rate, 32 to 320 kbps")
            sub.add_argument("--size", help="Output resolution, e.g. 1080x1920")
            sub.add_argument("--format", choices=("mp4","webm"), default="mp4")
            sub.add_argument("--start", type=float, help="First frame time in seconds, inclusive")
            sub.add_argument("--end", type=float, help="End time in seconds, exclusive")
            sub.add_argument("--duck", action="store_true", help="Attenuate separate audio under video dialogue")
    args = parser.parse_args()
    try:
        path = args.project.expanduser().resolve(strict=True)
        project = json.loads(path.read_text(encoding="utf-8"))
        if args.action == "check":
            data = validate(project, path.parent, fps=args.fps)
            clips = data["clips"]
            print(json.dumps({"clips":len(clips), "fps": data["fps"], "seconds":max(c["at"]+c["duration"] for c in clips)}))
        else:
            options = dict(size=args.size, fmt=args.format, duck=args.duck, fps=args.fps,
                           start=args.start, end=args.end, video_kbps=args.video_kbps,
                           audio_kbps=args.audio_kbps, preset=args.preset)
            options = {k: v for k, v in options.items() if v is not None}
            if args.action == "estimate":
                print(json.dumps(estimate(project, path.parent, **options)))
            else:
                print(render(project, path.parent, args.out, **options))
    except (OSError, ValueError, ImportError, KeyError, TypeError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
