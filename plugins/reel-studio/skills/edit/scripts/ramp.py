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

from project import media_info, number
from reel import FF, local, run

HZ = 48000
HOP = HZ // 50  # 20 ms, half a synthesis window
RADIUS = HOP // 2


class Curve:
    """Linear speed as a function of source time. Integrate dt/speed on each segment."""

    def __init__(self, spec, duration, target=None):
        number(duration, 1e-8, 86400, "duration")
        if isinstance(spec, str):
            spec = [list(map(float, key.split(":"))) for key in spec.split(",")]
        if not isinstance(spec, list) or not 1 <= len(spec) <= 64:
            raise ValueError("Use 1–64 keys")
        keys = []
        self.holds = []
        for key in spec:
            if not isinstance(key, (list, tuple)) or len(key) not in (2, 3):
                raise ValueError("Expected seconds:speed[:hold]")
            t = number(key[0], 0, duration, "time")
            rate = number(key[1], .25, 20, "speed")
            hold = number(key[2], 0, 3600, "hold") if len(key) == 3 else 0
            if (not keys and t != 0) or (keys and t <= keys[-1][0]):
                raise ValueError("Start at zero and use strictly increasing source times")
            keys.append((t, rate))
            self.holds.append(hold)
        self.count = len(keys)
        if keys[-1][0] < duration:
            keys.append((duration, keys[-1][1]))
            self.holds.append(0)
        self._integrate(keys)
        if target is not None:
            moving = number(target, 1e-8, 86400, "target") - sum(self.holds)
            if moving <= 0:
                raise ValueError("Target duration must exceed the combined freeze time")
            factor = self.motion[-1] / moving
            rates = [rate * factor for _, rate in keys]
            if min(rates) < .25-1e-10 or max(rates) > 20+1e-10:
                raise ValueError("Target duration requires speeds outside 0.25–20×")
            self._integrate([(t, max(.25, min(20, rate))) for (t, _), rate in zip(keys, rates)])
        self.points = [[t, rate, hold] for (t, rate), hold in zip(self.keys, self.holds)][:self.count]

    def _integrate(self, keys):
        self.keys = keys
        self.motion = [0.0]
        self.ends = [self.holds[0]]
        self.slopes = []
        for (start, a), (end, b) in zip(keys, keys[1:]):
            slope = (b-a)/(end-start) if abs(b-a) > 1e-8 else 0
            if not math.isfinite(slope):
                raise ValueError("Invalid curve slope")
            self.slopes.append(slope)
            seconds = math.log1p((b-a)/a)/slope if slope else (end-start)/a
            self.motion.append(self.motion[-1] + seconds)
            self.ends.append(self.ends[-1] + seconds + self.holds[len(self.slopes)])

    def source(self, t, moving=False):
        """Map presentation time to source seconds. Audio inserts silence separately."""
        ends = self.motion if moving else self.ends
        t = min(ends[-1], max(0, t))
        i = bisect.bisect_right(ends, t)-1
        if i < 0:
            return 0
        if i == len(self.slopes):
            return self.keys[-1][0]
        start, rate = self.keys[i]
        slope = self.slopes[i]
        elapsed = min(t-ends[i], self.motion[i+1]-self.motion[i])
        return min(self.keys[i+1][0], start + rate*(math.expm1(slope*elapsed)/slope if slope else elapsed))

    def expression(self):
        # A hold delays only *later* PTS, so even off-grid keys freeze the
        # frame visible at the key. Start the gap after the chosen frame.
        terms = []
        for i, slope in enumerate(self.slopes):
            start, rate = self.keys[i]
            dt = f"clip(T-{start},0,{self.keys[i+1][0]-start})"
            terms.append(f"log(1+({slope/rate})*{dt})/({slope})" if slope else f"{dt}/{rate}")
        for (start, _), hold in zip(self.keys, self.holds):
            if hold:
                terms.append(f"{hold}*gt(T,{start+1e-7})")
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


def silence(target, count):
    block = bytes(4 * HZ)
    while count > 0:
        target.write(block[:4*count])
        count -= HZ


def stretch(pcm, target, curve, count):
    # WSOLA runs on the moving portion only. Split its output at absolute
    # sample boundaries, including holds shorter than a synthesis hop.
    gaps = []
    remaining = count
    for at, end, hold in zip(curve.motion, curve.ends, curve.holds):
        if hold:
            size = round(end*HZ) - round((end-hold)*HZ)
            gaps.append((round(at*HZ), size))
            remaining -= size
    gaps.reverse()
    weights = [(1-math.cos(math.pi*i/(HOP-1)))/2 for i in range(HOP) for _ in range(2)]
    maximum = len(pcm)//2 - 2*HOP
    previous = 0
    written = 0
    for pos in range(0, remaining, HOP):
        n = 2*min(HOP, remaining-pos)
        if not pos:
            block = pcm[:n]
        else:
            ideal = round(HZ*curve.source((pos+HOP)/HZ, moving=True))-HOP
            at = align(pcm, previous+HOP, ideal, maximum)
            old = pcm[2*(previous+HOP):2*(previous+HOP)+n]
            new = pcm[2*at:2*at+n]
            block = new if at == previous+HOP else array.array(
                'h', (round(a+(b-a)*w) for a,b,w in zip(old,new,weights)))
            previous = at
        start = pos
        while gaps and gaps[-1][0] < pos+n//2:
            cut, size = gaps.pop()
            target.write(block[2*(start-pos):2*(cut-pos)])
            silence(target, size)
            written += size
            start = cut
        target.write(block[2*(start-pos):])
        written += n//2
    silence(target, count-written)


def audio(work, curve, count, start, seek):
    # Preserve delayed audio tracks relative to the selected video interval.
    fmt = "s16le" if sys.byteorder == "little" else "s16be"
    samples = math.ceil(curve.keys[-1][0]*HZ) + 2*HOP
    raw, remapped = work/"source.pcm", work/"output.pcm"
    run(FF + seek + ["-map", "0:a:0",
                     "-af", f"asetpts=PTS-({start})/TB,aresample={HZ}:async=1:first_pts=0,"
                            f"atrim=end_sample={samples-2*HOP},apad=whole_len={samples}",
                     "-ac", "2", "-f", fmt, str(raw)])
    with raw.open("rb") as f, remapped.open("xb") as target:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            with memoryview(data).cast('h') as pcm:
                stretch(pcm, target, curve, count)
    return ["-f", fmt, "-ar", str(HZ), "-ac", "2", "-i", str(remapped)]


def render(src, spec, out, fps=30, mute=False, interpolate=False, *, offset=0, length=None, target=None):
    src, out = local(src), out.expanduser().absolute()
    if out.suffix.lower() != ".mp4" or out.exists() or out.is_symlink():
        raise ValueError("Choose a fresh .mp4 filename")
    if type(fps) is not int or not 1 <= fps <= 120:
        raise ValueError("Expected 1–120 fps")
    item = media_info(src)
    if item["kind"] != "video":
        raise ValueError("Choose a local video")
    number(offset, 0, item["duration"], "offset")
    available = item["duration"] - offset
    length = available if length is None else number(length, 1e-8, available+1e-7, "length")
    curve = Curve(spec, length, target)
    frames = max(1, math.floor(curve.ends[-1]*fps + .5 + 1e-9))
    if frames > 86400*fps:
        raise ValueError("Choose a result no longer than 24 hours")
    probe = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                 "-select_streams", "V:0", "-show_entries", "stream=start_time", "-of", "json", str(src)])
    start = float(json.loads(probe.stdout)["streams"][0].get("start_time", 0)) + offset
    # Decode the keyframe before the cut so a sub-frame in point retains
    # its actual picture. Avoid rounding an arbitrary offset to a frame.
    seek = ["-copyts"]
    if offset > 2:
        seek += ["-ss", f"{offset-2:.9f}", "-noaccurate_seek"]
    seek += ["-protocol_whitelist", "file", "-i", str(src)]
    sound = item["audio"] and not mute
    filters = ["settb=1/12000000", f"setpts=PTS-({start})/TB",
               f"trim=end={length:.9f}", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "tpad=stop=3:stop_mode=clone"]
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
        args = FF + ["-xerror"] + seek
        if sound:
            args += audio(work, curve, round(frames*HZ/fps), start, seek)
        args += ["-map", "0:V:0", "-vf", ",".join(filters), "-c:v", "libx264",
                 "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p"]
        if sound:
            args += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
        run(args + ["-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", str(dest)])
        result = media_info(dest)
        if abs(result["duration"]-frames/fps) > .002 or result["audio"] != sound:
            raise ValueError("Unexpected export timing or audio")
        os.link(dest, out)
    return dict(path=str(out), fps=fps, frames=frames, duration=frames/fps, audio=sound, points=curve.points)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--curve", required=True, help="Comma-separated seconds:speed[:freeze_seconds] keys, e.g. 0:1,1:8:0.5,2:1")
    parser.add_argument("--out", "-o", type=Path, required=True)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--offset", type=float, default=0, help="In point in source seconds")
    parser.add_argument("--length", type=float, help="Selected source seconds starting at the in point")
    parser.add_argument("--duration", type=float, help="Fit output seconds by scaling speeds while retaining holds")
    parser.add_argument("--mute", action="store_true", help="Discard the source audio")
    parser.add_argument("--interpolate", action="store_true", help="Use slower motion-compensated synthesis")
    args = parser.parse_args()
    try:
        print(json.dumps(render(args.video, args.curve, args.out, args.fps, args.mute, args.interpolate,
                                offset=args.offset, length=args.length, target=args.duration)))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
