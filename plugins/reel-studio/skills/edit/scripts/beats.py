"""Cut local clips and indexed scenes to the accents of a supplied audio file."""
import argparse
import array
from bisect import bisect_left
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path

from beat_sections import plan
from captions import FPS
from project import FRAME_RATES, media_info, portable, validate
from reel import dimensions, local
from scenes import rank

RATE = 8000
HOP = 80  # 10 ms


def envelope(audio, start, duration):
    """Measure separate bass and broadband attacks to follow changing arrangements."""
    graph = ("[0:a:0]aresample=8000,aformat=channel_layouts=mono,asplit=2[a][b];"
             "[a]lowpass=f=220[low];[b]highpass=f=300[high];"
             "[low][high]join=inputs=2:channel_layout=stereo[signal]")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start),
           "-protocol_whitelist", "file", "-format_whitelist", "mov,wav,aiff,flac,ogg,mp3,aac",
           "-i", str(audio), "-t", str(duration),
           "-filter_complex", graph, "-map", "[signal]", "-f", "s16le", "-"]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace")[-600:])
    samples = array.array("h", result.stdout)
    if sys.byteorder == "big":
        samples.byteswap()
    del result
    levels = ([], [])
    for i in range(0, len(samples)-2*HOP+1, 2*HOP):
        for channel in (0, 1):
            values = samples[i+channel:i+2*HOP:2]
            levels[channel].append(math.sqrt(sum(v*v for v in values)/HOP))
    return levels


def detect(levels, min_gap=.28, strength=.30):
    """Return local attack times. Rank peaks by prominence and neighboring pulse support."""
    scores = [0.] * len(levels[0])
    for band in levels:
        peak = max(band, default=0)
        if peak < 8:
            continue
        for i, value in enumerate(band):
            # Reject steady tones and slow rises. Compare to the last 50 ms.
            previous = statistics.fmean(band[max(0, i-5):i]) if i else 0
            rise = value - previous
            if rise > max(peak*.012, previous*.27):
                scores[i] += rise / peak
    candidates = []
    for i, s in enumerate(scores):
        if not s or s < max(scores[max(0, i-4):i+5]):
            continue
        neighborhood = scores[max(0, i-150):i+151]
        if s >= max(strength*max(neighborhood), 3*statistics.median(neighborhood)):
            candidates.append(i)

    # Repeated accents win close calls with stray transients. Re-evaluate the
    # period locally rather than fitting one metronome to an entire recording.
    def weight(i):
        best = 0.
        for lag in range(round(min_gap*RATE/HOP), 101):
            if i < lag or i+lag >= len(scores):
                continue
            left = scores[i-lag]
            right = max(scores[i+lag-3:i+lag+4])
            best = max(best, min(left, right))
        return scores[i] + .6*best

    accepted = []
    occupied = bytearray(len(scores))
    gap = math.ceil(min_gap*RATE/HOP-1e-8)
    for i in sorted(candidates, key=weight, reverse=True):
        if occupied[i]:
            continue
        accepted.append(i*HOP/RATE)
        lo, hi = max(0, i-gap+1), min(len(scores), i+gap)
        occupied[lo:hi] = b"\1"*(hi-lo)
    return sorted(accepted)


def cut_grid(pulses, total, stride, changes, fps):
    """Count from the first accent and restart the count on each pace change."""
    positions = [0]
    count = 0
    changes = sorted(changes, reverse=True)
    for pulse in pulses:
        while changes and pulse >= changes[-1][0]:
            _, stride = changes.pop()
            count = 0
        frame = round(pulse*fps)
        if count % stride == 0 and min(frame-positions[-1], total-frame) >= round(.12*fps):
            positions.append(frame)
        count += 1
    if len(positions) < 2:
        raise ValueError("No usable beat cuts. Try --stride 1, lower --strength or a clearer pulse.")
    return positions + [total]


def sources(paths, index, query):
    """Candidate windows in supplied order, optionally filtered by indexed terms."""
    result = []
    for name in paths:
        path = local(name)
        info = media_info(path)
        if info["kind"] not in ("image", "video"):
            raise ValueError(f"Expected a video or image: {path.name}")
        end = math.inf if info["kind"] == "image" else info["duration"]
        result.append((path, info["kind"], 0., end))
    if index:
        index = index.expanduser()
        file = index/"index.json" if index.is_dir() else index
        scenes = json.loads(file.read_text(encoding="utf-8"))["scenes"]
        for scene in rank(scenes, query) if query else scenes:
            path = local(file.parent/scene["path"])
            info = media_info(path)
            a, b = scene["start"], scene["end"]
            if info["kind"] != "video" or not 0 <= a < b <= info["duration"]+.001:
                raise ValueError(f"Invalid scene in {path.name}")
            result.append((path, "video", a, b))
    if not result:
        raise ValueError("Provide videos, images or an index with matching scenes.")
    return result


def sequence(windows, points, fps, fit, reuse):
    """Rotate through available shots. Advance each source cursor after trimming."""
    cursor = [a for _, _, a, _ in windows]
    next_shot = 0
    clips = []
    for n, (first, last) in enumerate(zip(points, points[1:])):
        span = (last-first)/fps
        for j in range(len(windows)*(2 if reuse else 1)):
            i = (next_shot+j) % len(windows)
            path, kind, start, end = windows[i]
            offset = cursor[i] if j < len(windows) else start
            if offset+span <= end+.000001:
                clips.append(dict(id=f"shot-{n+1}", kind=kind, path=str(path), track=1,
                                  at=first/fps, duration=span, offset=offset, fit=fit, volume=0))
                cursor[i] = offset+span if kind == "video" else 0.
                next_shot = (i+1) % len(windows)
                break
        else:
            raise ValueError(f"No available shot covers {span:.2f}s at {first/fps:.2f}s. "
                             "Supply longer clips, lower --stride or allow --reuse.")
    return clips


def recover_pulses(levels, pulses, min_gap, strength):
    """Recover quiet onsets masked by a loud section on either side of a gap."""
    gaps = [b-a for a, b in zip(pulses, pulses[1:])]
    if len(gaps) < 4 or strength < .1:
        return pulses
    missing = []
    for i, gap in enumerate(gaps):
        nearby = gaps[max(0, i-4):i] + gaps[i+1:i+5]
        period = statistics.median(nearby)
        count = round(gap/period)
        if not 2 <= count <= 12 or abs(gap-count*period) > .15*period:
            continue
        if sum(abs(t-period) < .12*period for t in nearby) < 3:
            continue
        missing.extend((pulses[i]+j*gap/count, min(.06, period*.15)) for j in range(1, count))
    if not missing:
        return pulses

    # Only add a measured transient close to the local grid. Leave silence empty.
    weak = detect(levels, min_gap, max(.04, strength/4))
    if not weak:
        return pulses
    occupied = sorted(pulses)
    for expected, tolerance in missing:
        j = bisect_left(weak, expected)
        hit = min(weak[max(0, j-1):j+1], key=lambda t: abs(t-expected))
        i = bisect_left(occupied, hit)
        if (abs(hit-expected) < tolerance and
                all(abs(t-hit) >= min_gap-1e-8 for t in occupied[max(0, i-1):i+1])):
            occupied.insert(i, hit)
    return occupied


def analyze(audio, start, seconds, fps, meter=4, prompt="", finish=False,
            min_gap=.28, strength=.30, stride=None, changes=()):
    if not .25 <= seconds <= 1800:
        raise ValueError("Choose 0.25–1800 seconds of audio.")
    levels = envelope(audio, start, seconds)
    pulses = detect(levels, min_gap, strength)
    if len(pulses) < 2:
        raise ValueError("No clear pulse. Choose percussive audio or reduce --strength.")
    if stride is not None:
        points = cut_grid(pulses, round(seconds*fps), stride, changes, fps)
        return points, dict(pulses=pulses, cutFrames=points[1:-1])
    pulses = recover_pulses(levels, pulses, min_gap, strength)
    return plan(levels, pulses, seconds, fps, meter, prompt, finish, HOP/RATE)


def build(args):
    if args.out.suffix.lower() != ".json" or args.out.exists() or args.out.is_symlink():
        raise ValueError("Choose a fresh .json output path.")
    if not 0 <= args.strength <= 1 or not .1 <= args.min_gap <= 2 or (args.stride is not None and args.stride < 1):
        raise ValueError("Use strength 0–1, min-gap 0.1–2 and stride >= 1.")
    if args.query and not args.index:
        raise ValueError("--query requires --index.")
    audio = local(args.audio)
    info = media_info(audio)
    if info["kind"] != "audio" or not 0 <= args.start < info["duration"]:
        raise ValueError("Choose an audio file and a start time within it.")
    available = info["duration"]-args.start
    seconds = available if args.duration is None else args.duration
    if not .25 <= seconds <= min(1800, available+.000001):
        raise ValueError("Choose 0.25–1800 seconds of available audio using --start and --duration.")
    changes = []
    for pace in args.pace:
        at, stride = pace.split(":")
        if not 0 <= float(at) < seconds or int(stride) < 1:
            raise ValueError("Use --pace SECONDS:STRIDE within the selected audio.")
        changes.append((float(at), int(stride)))
    windows = sources(args.media, args.index, args.query)
    w, h = dimensions(media_info(windows[0][0]), args.size)
    smart = args.smart or args.prompt or args.end_on_accent or args.meter
    if smart and (args.pace or args.stride is not None):
        raise ValueError("Use either smart section rules or manual --pace and --stride.")
    fps = args.fps
    points, report = analyze(audio, args.start, seconds, fps, args.meter or 4, args.prompt,
                             args.end_on_accent, args.min_gap, args.strength,
                             None if smart else (args.stride or 1), changes)
    duration = points[-1]/fps
    clips = sequence(windows, points, fps, args.fit, args.reuse)
    volume = args.volume if args.volume is not None else (.25 if args.dialogue else 1)
    clips.append(dict(id="soundtrack", kind="audio", track=0, path=str(audio),
                      offset=args.start, at=0, duration=duration, volume=volume))
    if args.dialogue:
        source = local(args.dialogue)
        voice = media_info(source)
        if not voice["audio"] or voice["kind"] not in ("audio", "video"):
            raise ValueError("Choose a dialogue recording with sound.")
        span = min(duration, round(voice["duration"]*fps)/fps)
        clips.append(dict(id="dialogue", kind=voice["kind"], track=2, path=str(source),
                          at=0, duration=span, role="voice", opacity=0, volume=1))
    project = dict(version=2, fps=fps, name="Beat sync", width=w, height=h, clips=clips,
                   beatSync=report)
    validate(project, args.out.parent)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(portable(project, args.out.parent), file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(f"{args.out} ({len(report['pulses'])} accents, {len(points)-1} shots, {duration:.2f}s)")
    if report.get("unmatched"):
        print("No matching sections for " + ", ".join(report["unmatched"]), file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("media", type=Path, nargs="*")
    parser.add_argument("--out", "-o", required=True, type=Path)
    parser.add_argument("--index", type=Path, help="Local scene index or index.json")
    parser.add_argument("--query", help="Filter scenes by visible or spoken terms")
    parser.add_argument("--start", type=float, default=0, help="Offset in the audio file, seconds")
    parser.add_argument("--duration", type=float, help="Use a section of the audio file, seconds")
    parser.add_argument("--stride", type=int, help="Cut every N accents (default 1)")
    parser.add_argument("--smart", action="store_true", help="Estimate sections and vary shot lengths")
    parser.add_argument("--prompt", default="", help="Section instructions in English or Russian")
    parser.add_argument("--meter", type=int, choices=(2, 3, 4, 6), help="Beats per bar in smart mode (default 4)")
    parser.add_argument("--end-on-accent", action="store_true", help="End smart edit on the last hit")
    parser.add_argument("--fps", type=int, choices=FRAME_RATES, default=FPS)
    parser.add_argument("--dialogue", type=Path, help="Keep a separate continuous voice from audio or video")
    parser.add_argument("--pace", action="append", default=[], metavar="SECONDS:STRIDE")
    parser.add_argument("--strength", type=float, default=.30, help="Minimum relative attack, 0 to 1")
    parser.add_argument("--min-gap", type=float, default=.28, help="Minimum pulse spacing, seconds")
    parser.add_argument("--size", default="1080x1920")
    parser.add_argument("--fit", default="cover", choices=("contain", "cover"))
    parser.add_argument("--volume", type=float, help="Bed level (default 1, or 0.25 with dialogue)")
    parser.add_argument("--reuse", action="store_true", help="Allow reusing exhausted source windows")
    args = parser.parse_args()
    args.out = args.out.expanduser()
    try:
        build(args)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
