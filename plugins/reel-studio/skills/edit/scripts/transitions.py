"""Join two local videos or make a Reel Studio project with a rendered transition."""
import argparse
import contextlib
import json
import math
import os
import random
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

from captions import FPS
from project import media_info, validate
from reel import FF, dimensions, local, probe

STYLES = ("zoom-in", "zoom-out", "swipe", "light-leak", "film-burn")
RATE = 48000


def ease(t, start=0, end=1):
    t = min(1, max(0, (t-start)/(end-start)))
    return t*t*(3-2*t)


def field(style, size):
    """Build a fixed exposure map. Moving the wavefront through it avoids flicker."""
    if style not in ("light-leak", "film-burn"):
        return None
    n = 192
    if style == "light-leak":
        values = [round(255*(.78*x+.22*y)/(n-1)) for y in range(n) for x in range(n)]
    else:
        rng = random.Random(37)
        cloud = Image.new("L", (n, n), 128)
        for side, strength in ((5, .47), (12, .26), (31, .12), (91, .06), (192, .035)):
            layer = Image.frombytes("L", (side, side), bytes(rng.randrange(256) for _ in range(side**2)))
            cloud = Image.blend(cloud, layer.resize((n, n), Image.Resampling.BICUBIC), strength)
        values = []
        for y in range(n):
            for x in range(n):
                radius = math.hypot((x/n-.14)*.9, y/n-.74)
                values.append(round(radius*180 + cloud.getpixel((x, y))))
    image = Image.new("I", (n, n))
    image.putdata(values)
    lo, hi = image.getextrema()
    image = image.point(lambda x: (x-lo)*(255/(hi-lo))).convert("L")
    return image.resize(size, Image.Resampling.BICUBIC)


def exposure(a, b, t, style, wave):
    front = t*1.36-.18
    colors = []
    for i in range(256):
        z = i/255-front
        if style == "film-burn":
            rim = math.exp(-((z/.075)**2))
            fire = math.exp(-((z/.028)**2))
            colors.append((255*rim**.5, 125*rim+130*fire, 45*rim+189*fire))
        else:
            glow = math.exp(-((z/.19)**2))
            streak = math.exp(-(((z+.085)/.052)**2))
            strength = math.sin(math.pi*t)
            colors.append(tuple(strength*v for v in (232*glow+23*streak, 110*glow+121*streak,
                                                       48*glow+118*streak)))
    if style == "film-burn":
        mask = wave.point([round(255*ease(front-i/255, -.032, .032)) for i in range(256)])
        base = Image.composite(b, a, mask)
    else:
        base = Image.blend(a, b, ease(t, .21, .79))
    light = Image.merge("RGB", [wave.point(list(map(round, channel))) for channel in zip(*colors)])
    return ImageChops.screen(base, light)


def zoom(image, factor):
    w, h = image.size
    dx, dy = .5*w*(1-1/factor), .5*h*(1-1/factor)
    return image.resize((w, h), Image.Resampling.BICUBIC, box=(dx, dy, w-dx, h-dy))


def frame(a, b, t, style, wave, step):
    if t <= 0 or t >= 1:
        return a if t <= 0 else b
    if wave is not None:
        return exposure(a, b, t, style, wave)
    if style == "swipe":
        sample = Image.new("RGB", a.size)
        dx = round(a.width*ease(t))
        sample.paste(a, (-dx, 0))
        sample.paste(b, (a.width-dx, 0))
        # Estimate shutter travel from the derivative of the eased swipe.
        radius = a.width*6*t*(1-t)*step*.14
        try:
            return sample.filter(ImageFilter.BoxBlur((radius, 0)))
        except TypeError:  # Older Pillow releases support only symmetric blurs.
            return sample
    # Sub-frame samples give the zoom a short radial shutter blur.
    result = None
    primary, other = (a, b) if style == "zoom-in" else (b, a)
    for i, dt in enumerate((-.32, 0, .32)):
        p = t+dt*step
        u = p if style == "zoom-in" else 1-p
        sample = Image.blend(zoom(primary, 1+.85*ease(u)**2), other, ease(u, .28, .94))
        result = sample if i == 0 else Image.blend(result, sample, 1/(i+1))
    return result


def normalized(size, fit, start, end):
    w, h = size
    if fit == "cover":
        resize = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}"
    else:
        resize = (f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                  f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
    return (f"fps={FPS}:start_time=0,tpad=stop_mode=clone:stop=2,"
            f"trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS,{resize},setsar=1")


def source(path):
    return ["-threads", "2", "-protocol_whitelist", "file", "-i", str(path)]


@contextlib.contextmanager
def pipe(args, writing=False):
    with tempfile.TemporaryFile() as logs:
        options = {"stdin" if writing else "stdout": subprocess.PIPE}
        process = subprocess.Popen(FF + ["-xerror", "-filter_threads", "2"] + args, stderr=logs, **options)
        stream = process.stdin if writing else process.stdout
        try:
            with stream:
                yield stream
            process.wait()
        except BrokenPipeError:
            process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            logs.seek(0)
            raise ValueError(f"Transition failed: {logs.read().decode(errors='replace')[-1200:]}")


def encoder(paths, media, counts, overlap, size, fit, layer, dest):
    """Read the overlap on stdin. Standalone exports splice it between the two source tails."""
    raw = ["-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", "%dx%d" % size,
           "-framerate", str(FPS), "-i", "pipe:0"]
    args = raw
    maps = []
    if not layer:
        args = ["-filter_complex_threads", "2"] + source(paths[0]) + source(paths[1]) + raw
        graph = [
            "[0:V:0]"+normalized(size, fit, 0, counts[0]-overlap)+",format=yuv420p[left]",
            "[1:V:0]"+normalized(size, fit, overlap, counts[1])+",format=yuv420p[right]",
            "[2:v]format=yuv420p,setsar=1[mid]",
            f"[left][mid][right]concat=n=3:v=1:a=0,setpts=N/({FPS}*TB)[video]"
        ]
        maps += ["-map", "[video]"]
        if any(m["audio"] for m in media):
            for i, (m, count) in enumerate(zip(media, counts)):
                n = round(count*RATE/FPS)
                sound = (f"[{i}:a:0]aresample={RATE}:async=1:first_pts=0,"
                         f"aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_len={n}"
                         if m["audio"] else f"anullsrc=r={RATE}:cl=stereo")
                graph.append(f"{sound},atrim=end_sample={n},asetpts=N/SR/TB[a{i}]")
            graph.append(f"[a0][a1]acrossfade=ns={round(overlap*RATE/FPS)}:c1=tri:c2=tri[audio]")
            maps += ["-map", "[audio]", "-c:a", "aac", "-b:a", "192k"]
        args += ["-filter_complex", ";".join(graph)] + maps
    return args + ["-c:v", "libx264", "-threads", "3", "-pix_fmt", "yuv420p", "-preset", "veryfast",
                   "-crf", "16", "-r", str(FPS), "-map_metadata", "-1", "-movflags", "+faststart", str(dest)]


def project_file(folder, output, paths, counts, overlap, size, fit, style):
    duration, start = overlap/FPS, (counts[0]-overlap)/FPS
    originals = [dict(kind="video", id=f"source-{i}", path=str(path), track=i,
                      at=start if i else 0, duration=count/FPS, fit=fit)
                 for i, (path, count) in enumerate(zip(paths, counts))]
    originals[0]["fadeOut"] = duration
    originals[1]["fadeIn"] = duration
    overlay = dict(kind="video", id=style, path="transition.mp4", track=2,
                   at=start, duration=duration, volume=0)
    data = dict(version=2, fps=FPS, name=style, width=size[0], height=size[1], clips=originals+[overlay])
    validate(data, folder)
    for clip, path in zip(originals, paths):
        clip["path"] = os.path.relpath(path, output.resolve())
    (folder/"project.json").write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


def join(first, second, output, style, duration=.6, size="source", fit="cover", project=False):
    output = Path(output).expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a fresh destination: {output}")
    if not project and output.suffix.lower() != ".mp4":
        raise ValueError("Choose an MP4 output or use --project with a directory")
    if style not in STYLES or fit not in ("contain", "cover"):
        raise ValueError("Unsupported transition style or fit")
    paths = [local(first), local(second)]
    media = [media_info(p) for p in paths]
    if any(m["kind"] != "video" for m in media):
        raise ValueError("Select two video clips")
    counts = [round(m["duration"]*FPS) for m in media]
    if not math.isfinite(duration) or duration > 10 or duration < 0:
        raise ValueError("Choose a transition from 3 frames to 10 seconds")
    overlap = round(duration*FPS)
    if overlap < 3 or overlap >= min(counts):
        raise ValueError("Use at least three frames and leave a frame outside the overlap on both clips")
    size = dimensions(media[0], size)
    if min(size) < 64 or max(size) > 4096:
        raise ValueError("Choose even dimensions from 64 to 4096")
    output.parent.mkdir(parents=True, exist_ok=True)
    wave = field(style, size)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp).resolve()/"edit"
        folder.mkdir()
        dest = folder/"transition.mp4"
        with contextlib.ExitStack() as stack:
            inputs = []
            for path, start in zip(paths, (counts[0]-overlap, 0)):
                decode = source(path)+["-map", "0:V:0", "-vf", normalized(size, fit, start, start+overlap),
                                       "-an", "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
                inputs.append(stack.enter_context(pipe(decode)))
            target = stack.enter_context(pipe(encoder(paths, media, counts, overlap, size, fit, project, dest), True))
            for i in range(overlap):
                a, b = [Image.frombytes("RGB", size, s.read(size[0]*size[1]*3)) for s in inputs]
                target.write(frame(a, b, i/(overlap-1), style, wave, 1/(overlap-1)).tobytes())
        result = probe(dest)
        length = (overlap if project else sum(counts)-overlap)/FPS
        if (abs(result["duration"]-length) > .5/FPS or
                bool(result["audio"]) != (not project and any(m["audio"] for m in media)) or
                (result["audio_duration"] and abs(result["audio_duration"]-length) > .04)):
            raise ValueError(f"Unexpected transition duration or audio: {result}")
        if project:
            project_file(folder, output, paths, counts, overlap, size, fit, style)
            output.mkdir()
            for item in (dest, folder/"project.json"):
                item.rename(output/item.name)
            return output/"project.json"
        os.link(dest, output)
        return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first")
    parser.add_argument("second")
    parser.add_argument("--style", choices=STYLES, required=True)
    parser.add_argument("--duration", type=float, default=.6, help="Overlap in seconds (default 0.6)")
    parser.add_argument("--size", default="source", help="First input resolution or e.g. 1080x1920")
    parser.add_argument("--fit", default="cover", choices=("cover", "contain"))
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("-o", "--out", type=Path)
    dest.add_argument("--project", type=Path, help="New folder for a v2 timeline and overlap layer")
    args = parser.parse_args()
    try:
        print(join(args.first, args.second, args.out or args.project, args.style, args.duration,
                   args.size, args.fit, bool(args.project)))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
