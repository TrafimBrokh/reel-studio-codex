"""Pick one foreground object by point. Write a transparent preview PNG or tracked ProRes MOV."""
import argparse
import os
from pathlib import Path
import platform
import sys
import tempfile

from matte import process
from project import integer, media_info, number
from reel import FF, run
from vision_stream import decode, shot


def prepare(video, start, duration, fps):
    integer(fps, 1, 120, "fps")
    clip, size = shot(video, start, duration, fps)
    w, h = size
    if not (1 <= w <= 8192 and 1 <= h <= 8192 and w*h <= 16777216):
        raise ValueError("Use up to 16 megapixels and 8192 pixels per side")
    return clip, size


def compile_worker(folder):
    """Reuse the executable only inside the private temporary session directory."""
    if sys.platform != "darwin" or int(platform.mac_ver()[0].split(".")[0]) < 14:
        raise ValueError("Smart Mask needs macOS 14+ and Xcode command line tools")
    worker = folder / "smart-mask"
    if not worker.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            built = Path(temp) / "worker"
            run(["xcrun", "swiftc", "-j", "1", "-O", str(Path(__file__).with_suffix(".swift")),
                 "-o", str(built)])
            try:
                os.link(built, worker)
            except FileExistsError:
                pass  # Another editor request finished compiling first.
    return worker


def render(video, output, point, start=0, duration=None, fps=30, *, cache=None):
    output = Path(output).expanduser().absolute()
    suffix = output.suffix.lower()
    if suffix not in (".png", ".mov") or output.exists() or output.is_symlink():
        raise ValueError("Choose a new .png preview or .mov output")
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        raise ValueError("Select one point on the subject")
    x, y = [number(value, 0, 1, "point") for value in point]
    clip, (w, h) = prepare(video, start, duration, fps)
    preview = suffix == ".png"
    audio = media_info(clip["path"])["audio"] and not preview
    if preview:
        clip["duration"] = 1/fps
    reader = decode(clip, fps) + ["-pix_fmt", "bgra", "-f", "rawvideo", "pipe:1"]
    writer = FF + ["-f", "rawvideo", "-pixel_format", "bgra", "-video_size", f"{w}x{h}",
                   "-framerate", str(fps), "-i", "pipe:0"]
    if audio:
        samples = round(clip["duration"]*48000)
        writer += ["-ss", str(start), "-protocol_whitelist", "file", "-i", clip["path"],
                   "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-af",
                   f"aresample=48000:async=1:first_pts=0,apad=whole_len={samples},atrim=end_sample={samples}"]
    if preview:
        writer += ["-frames:v", "1", "-pix_fmt", "rgba", "-update", "1"]
    else:
        writer += ["-c:v", "prores_ks", "-profile:v", "4", "-alpha_bits", "16",
                   "-pix_fmt", "yuva444p10le", "-map_metadata", "-1"]
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        result = folder / ("selection" + suffix)
        worker = compile_worker(cache or folder)
        select = list(map(str, (worker, w, h, x, y)))
        process([reader, select, writer + [str(result)]], folder)
        check = media_info(result)
        if (not check["alpha"] or (check["width"], check["height"]) != (w, h)
                or check["audio"] != audio
                or (not preview and abs(check["duration"]-clip["duration"]) > .5/fps)):
            raise ValueError("Unexpected output dimensions, duration or alpha/audio streams")
        os.link(result, output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("-o", "--out", type=Path, required=True)
    parser.add_argument("--point", type=float, nargs=2, metavar=("X", "Y"), required=True,
                        help="Coordinates from 0 to 1 from top left of the first frame")
    parser.add_argument("--start", type=float, default=0, help="Source time in seconds")
    parser.add_argument("--duration", type=float, help="Shot length in seconds")
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    try:
        print(render(args.video, args.out, args.point, args.start, args.duration, args.fps))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
