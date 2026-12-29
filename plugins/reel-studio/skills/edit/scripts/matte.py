"""Remove the background of a local video with Apple Vision. Outputs always use 30 fps."""
import argparse
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from reel import FF, local, probe, run


def process(commands, temp):
    """Stream frames without buffering the clip or blocking on a full stderr pipe."""
    jobs = []
    try:
        for index, command in enumerate(commands):
            incoming = jobs[-1].stdout if jobs else subprocess.DEVNULL
            outgoing = subprocess.PIPE if index < len(commands) - 1 else subprocess.DEVNULL
            with (temp/f"{index}.log").open("wb") as error_log:
                jobs.append(subprocess.Popen(command, stdin=incoming, stdout=outgoing, stderr=error_log))
            if index:
                incoming.close()
        for job in reversed(jobs):
            job.wait()
    finally:
        for job in reversed(jobs):
            if job.stdout:
                job.stdout.close()
            if job.poll() is None:
                job.kill()
            job.wait()
    logs = [(temp/f"{i}.log").read_text(encoding="utf-8", errors="replace")[-1200:].strip()
            for i in range(len(commands))]
    if any(job.returncode for job in jobs):
        raise ValueError("\n".join(filter(None, logs)) or "Video pipeline failed")
    print(logs[1], file=sys.stderr)


def matte(args, temp):
    src = local(args.video)
    info = probe(src)
    width, height = info["width"], info["height"]
    if not 1 <= width <= 8192 or not 1 <= height <= 8192:
        raise ValueError("Vision input dimensions must be in the range 1–8192")
    if args.background and (width % 2 or height % 2):
        raise ValueError("H.264 output needs even dimensions. Use a transparent MOV for odd sizes.")
    size = f"{width}x{height}"
    worker = temp/"matte"
    run(["xcrun", "swiftc", "-O", str(Path(__file__).with_suffix(".swift")), "-o", str(worker)])
    result = temp/("cutout.mp4" if args.background else "cutout.mov")
    decode = FF + ["-xerror", "-i", str(src), "-map", f"0:{info['index']}", "-vf",
                   f"fps=30:start_time=0,scale={width}:{height},setsar=1",
                   "-f", "rawvideo", "-pix_fmt", "bgra", "pipe:1"]
    segment = [str(worker), str(width), str(height), args.mode, args.quality]
    encode = FF + ["-f", "rawvideo", "-pixel_format", "bgra", "-video_size", size,
                   "-framerate", "30", "-i", "pipe:0"]
    if info["audio"]:
        encode += ["-i", str(src)]
    if args.background:
        graph = (f"color=c=0x{args.background[1:]}:s={size}:r=30[bg];"
                 "[bg][0:v]overlay=shortest=1:alpha=straight[composite]")
        encode += ["-filter_complex", graph, "-map", "[composite]", "-c:v", "libx264",
                   "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "17"]
    else:
        encode += ["-map", "0:v", "-c:v", "prores_ks", "-profile:v", "4", "-alpha_bits", "16",
                   "-pix_fmt", "yuva444p10le"]
    if info["audio"]:
        samples = max(1, round(info["duration"]*30)) * 1600
        encode += ["-map", "1:a:0", "-af", "aresample=48000:async=1:first_pts=0,"
                   f"apad=whole_len={samples},atrim=end_sample={samples}",
                   "-c:a", "aac", "-b:a", "192k"]
    encode += ["-map_metadata", "-1", "-movflags", "+faststart", str(result)]
    process([decode, segment, encode], temp)
    check = probe(result)
    if (abs(check["duration"] - info["duration"]) > .08 or
            (check["width"], check["height"]) != (width, height) or
            (info["audio"] and (not check["audio"] or
             abs(check["duration"] - check["audio_duration"]) > .10))):
        raise ValueError(f"Unexpected output duration, size or streams: {check}")
    if not args.background:
        fmt = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                   "stream=pix_fmt", "-of", "csv=p=0", str(result)]).stdout.strip()
        if not fmt.startswith("yuva"):
            raise ValueError(f"Missing alpha channel in {fmt}")
    os.link(result, args.out)
    print(args.out.resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("-o", "--out", required=True, type=Path, help="New .mov, or .mp4 with --background")
    parser.add_argument("--mode", choices=["person", "object"], default="person")
    parser.add_argument("--quality", choices=["fast", "balanced", "accurate"], default="accurate",
                        help="Person mode only")
    parser.add_argument("--background", help="Composite on a solid '#RRGGBB' background and write MP4")
    args = parser.parse_args()
    minimum = 14 if args.mode == "object" else 12
    if sys.platform != "darwin" or int(platform.mac_ver()[0].split(".")[0]) < minimum:
        parser.error(f"{args.mode} mode requires macOS {minimum}+")
    if args.mode == "object" and args.quality != "accurate":
        parser.error("Quality settings apply only to person mode")
    if args.background is not None and not re.fullmatch(r"#[a-fA-F0-9]{6}", args.background):
        parser.error("Use --background '#RRGGBB'")
    args.out = args.out.expanduser()
    ext = ".mp4" if args.background else ".mov"
    if args.out.suffix.lower() != ext or args.out.exists() or args.out.is_symlink():
        parser.error(f"Choose a new {ext} output path")
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
            matte(args, Path(tmp))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
