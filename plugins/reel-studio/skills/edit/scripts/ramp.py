"""Render a continuous speed curve as an importable SDR MP4, optionally preserving pitch."""
import argparse
import array
import bisect
import json
import math
import mmap
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from project import media_info
from reel import FF, local, run

HZ = 48000
HOP = HZ // 50  # 20 ms, half a synthesis window
RADIUS = HOP // 2


class Curve:
    """Linear speed as a function of source time. Integrate dt/speed on each segment."""

    def __init__(self, spec, duration):
        keys = []
        for pair in spec.split(","):
            t, rate = map(float, pair.split(":"))
            if not (0 <= t <= duration and .25 <= rate <= 4):
                raise ValueError(f"Expected source seconds in [0,{duration}] and speed in [0.25,4]")
            if keys and t <= keys[-1][0]:
                raise ValueError("Source times must be strictly increasing")
            keys.append((t, rate))
        if keys[0][0] != 0 or len(keys) > 64:
            raise ValueError("Start at zero and use at most 64 keys")
        if keys[-1][0] < duration:
            keys.append((duration, keys[-1][1]))
        self.keys = keys
        self.ends = [0.0]
        self.slopes = []
        for (start, a), (end, b) in zip(keys, keys[1:]):
            slope = (b-a)/(end-start) if abs(b-a) > 1e-8 else 0
            if not math.isfinite(slope):
                raise ValueError("Invalid curve slope")
            self.slopes.append(slope)
            seconds = math.log(b/a)/slope if slope else (end-start)/a
            self.ends.append(self.ends[-1] + seconds)

    def source(self, t):
        """Map an output time back to its source position, e.g. for an audio window."""
        t = min(self.ends[-1], max(0, t))
        i = min(len(self.slopes)-1, bisect.bisect_right(self.ends, t)-1)
        start, rate = self.keys[i]
        slope = self.slopes[i]
        elapsed = t-self.ends[i]
        return start + rate*(math.expm1(slope*elapsed)/slope if slope else elapsed)

    def expression(self):
        # Summing clamped pieces avoids branching and keeps log arguments positive.
        terms = []
        for i, slope in enumerate(self.slopes):
            start, rate = self.keys[i]
            dt = f"clip(T-{start},0,{self.keys[i+1][0]-start})"
            terms.append(f"log(1+({slope/rate})*{dt})/({slope})" if slope else f"{dt}/{rate}")
        return "(" + "+".join(terms) + ")/TB"


def align(pcm, tail, ideal, maximum):
    """Match the previous overlap near the absolute curve position (WSOLA)."""
    lo, hi = max(0, ideal-RADIUS), min(maximum, ideal+RADIUS)
    if lo >= hi:
        return min(max(ideal, 0), maximum)
    if lo <= tail <= hi:
        return tail  # Consecutive source samples are already a perfect match.
    # Compare whichever channel is louder. Use a sparse search, then refine at 48 kHz.
    channel = max((0, 1), key=lambda ch: sum(x*x for x in pcm[2*tail+ch:2*(tail+HOP):32]))
    anchor = 2*tail+channel
    best = min(hi, max(lo, ideal))
    for stride, step in ((4, 30), (1, 6)):
        ref = list(pcm[anchor:anchor+2*HOP:step])
        energy = sum(x*x for x in ref)
        if not energy:
            return min(hi, max(lo, ideal))
        peak = -2
        for offset in range(lo, hi+1, stride):
            start = 2*offset+channel
            clip = pcm[start:start+2*HOP:step]
            power = sum(x*x for x in clip)
            dot = sum(a*b for a, b in zip(ref, clip))
            score = dot / math.sqrt(energy*power+1) - .025*abs(offset-ideal)/RADIUS
            if score > peak:
                peak, best = score, offset
        lo, hi = max(lo, best-4), min(hi, best+4)
    return best


def stretch(pcm, target, curve, count):
    # Fixed output hops, variable input hops. Re-anchor every hop to avoid cumulative drift.
    weights = [(1-math.cos(math.pi*i/(HOP-1)))/2 for i in range(HOP) for _ in range(2)]
    maximum = len(pcm)//2 - 2*HOP
    previous = 0
    for pos in range(0, count, HOP):
        n = 2*min(HOP, count-pos)
        if not pos:
            target.write(pcm[:n])
            continue
        ideal = round(HZ*curve.source((pos+HOP)/HZ))-HOP
        at = align(pcm, previous+HOP, ideal, maximum)
        old = pcm[2*(previous+HOP):2*(previous+HOP)+n]
        new = pcm[2*at:2*at+n]
        if at == previous+HOP:
            target.write(new)
        else:
            block = array.array('h', (round(a+(b-a)*w) for a,b,w in zip(old,new,weights)))
            target.write(block)
        previous = at


def audio(src, work, curve, count):
    # Preserve delayed audio tracks relative to the first video presentation timestamp.
    info = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                "-select_streams", "V:0", "-show_entries", "stream=start_time", "-of", "json", str(src)])
    start = float(json.loads(info.stdout)["streams"][0].get("start_time", 0))
    fmt = "s16le" if sys.byteorder == "little" else "s16be"
    samples = math.ceil(curve.keys[-1][0]*HZ) + 2*HOP
    raw, remapped = work/"source.pcm", work/"output.pcm"
    run(FF + ["-copyts", "-protocol_whitelist", "file", "-i", str(src), "-map", "0:a:0",
              "-af", f"asetpts=PTS-({start})/TB,aresample={HZ}:async=1:first_pts=0,"
                     f"apad=whole_len={samples},atrim=end_sample={samples}",
              "-ac", "2", "-f", fmt, str(raw)])
    with raw.open("rb") as f, remapped.open("xb") as target:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            with memoryview(data).cast('h') as pcm:
                stretch(pcm, target, curve, count)
    return ["-f", fmt, "-ar", str(HZ), "-ac", "2", "-i", str(remapped)]


def render(src, spec, out, fps=30, mute=False, interpolate=False):
    src, out = local(src), out.expanduser().absolute()
    if out.suffix.lower() != ".mp4" or out.exists() or out.is_symlink():
        raise ValueError("Choose a fresh .mp4 filename")
    if type(fps) is not int or not 1 <= fps <= 120:
        raise ValueError("Expected 1–120 fps")
    item = media_info(src)
    if item["kind"] != "video":
        raise ValueError("Choose a local video")
    curve = Curve(spec, item["duration"])
    frames = max(1, round(curve.ends[-1]*fps))
    sound = item["audio"] and not mute
    filters = ["setpts=PTS-STARTPTS", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "tpad=stop=3:stop_mode=clone"]
    if interpolate:
        rate = math.ceil(fps/min(s for _,s in curve.keys))
        filters.append(f"minterpolate=fps={rate}:mi_mode=mci:mc_mode=aobmc:vsbmc=1")
    # The clock divides common capture rates exactly. Allow two ticks of rounding
    # before rounding up, or identical input/output rates can skip a frame.
    filters += ["settb=1/12000000", f"setpts='max(0,{curve.expression()}-2)'",
                f"fps={fps}:round=up:start_time=0",
                f"tpad=stop={frames}:stop_mode=clone", f"trim=end_frame={frames}"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        dest = work/"render.mp4"
        args = FF + ["-xerror", "-protocol_whitelist", "file", "-i", str(src)]
        if sound:
            args += audio(src, work, curve, round(frames*HZ/fps))
        args += ["-map", "0:V:0", "-vf", ",".join(filters), "-c:v", "libx264",
                 "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p"]
        if sound:
            args += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
        run(args + ["-map_metadata", "-1", "-movflags", "+faststart", str(dest)])
        result = media_info(dest)
        if abs(result["duration"]-frames/fps) > .002 or result["audio"] != sound:
            raise ValueError("Unexpected export timing or audio")
        os.link(dest, out)
    return dict(path=str(out), fps=fps, frames=frames, duration=frames/fps, audio=sound)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--curve", required=True, help="Comma-separated input_seconds:speed keys, e.g. 0:1,1:2,2:0.5")
    parser.add_argument("--out", "-o", type=Path, required=True)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--mute", action="store_true", help="Discard the source audio")
    parser.add_argument("--interpolate", action="store_true", help="Use slower motion-compensated synthesis")
    args = parser.parse_args()
    try:
        print(json.dumps(render(args.video, args.curve, args.out, args.fps, args.mute, args.interpolate)))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
