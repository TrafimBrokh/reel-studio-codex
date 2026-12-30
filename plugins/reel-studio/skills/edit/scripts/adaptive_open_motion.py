"""Sample opening video activity on the edit clock without retaining any pictures."""
import heapq
import math
from pathlib import Path
import subprocess

from project import integer, number


SECONDS, RATE, SIDE = 5, 4, 32
FORMATS = "mov,matroska,webm,avi,mpeg,mpegts,mpegvideo"


def _spans(project, track):
    """Yield continuous runs of the top base video, including sub-tick edits."""
    clips = project["clips"]
    states = project.get("trackSettings", {})
    starts = {}
    edges = {SECONDS}
    for i, clip in enumerate(clips):
        if clip["kind"] != "video" or clip.get("karaoke"):
            continue
        layer = integer(clip["track"], 0, 31, "track")
        if layer >= track or states.get(str(layer), {}).get("hidden"):
            continue
        if clip.get("opacity", 1) == 0 and not clip.get("keyframes"):
            continue
        start = number(clip["at"], 0, 86400, "at")
        if start >= SECONDS:
            continue
        end = min(SECONDS, start + number(clip["duration"], .0001, 86400, "duration"))
        starts.setdefault(start, []).append((-layer, -i, end))
        edges.update((start, end))

    # Match the compositor's stable track order. An obscured clip starting or
    # ending behind the visible picture must not increment the cut count.
    active = []
    current, left = None, 0
    for t in sorted(edges):
        for entry in starts.get(t, ()):
            heapq.heappush(active, entry)
        while active and active[0][2] <= t:
            heapq.heappop(active)
        visible = -active[0][1] if active else None
        if visible != current:
            if current is not None:
                yield clips[current], left, t
            current, left = visible, t


def _continuous(a, b):
    """Validated paths are absolute. Passage IDs and audio edits do not change the picture."""
    if a.get("keyframes") or b.get("keyframes") or a.get("fadeOut") or b.get("fadeIn"):
        return False
    fields = ("path", "fit", "crop", "scale", "rotation", "x", "y", "opacity", "effect",
              "strength", "saturation", "contrast", "brightness", "mask", "maskPath")
    if any(a.get(key) != b.get(key) for key in fields):
        return False
    speed = a.get("speed", 1)
    expected = a.get("offset", 0) + (b["at"] - a["at"]) * speed
    return speed == b.get("speed", 1) and abs(expected - b.get("offset", 0)) < 1e-6


def _runs(project, track):
    runs = []
    for clip, start, end in _spans(project, track):
        if runs and abs(start - runs[-1][2]) < 1e-6 and _continuous(runs[-1][0], clip):
            previous, first, _ = runs[-1]
            runs[-1] = previous, first, end
        else:
            runs.append((clip, start, end))
    return runs


def _pixels(clip, first, count):
    path = Path(clip["path"])
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError("Expected a resolved local video")
    speed = number(clip.get("speed", 1), .25, 4, "speed")
    offset = number(clip.get("offset", 0), 0, 86400, "offset")
    seek = offset + max(0, first - clip["at"]) * speed
    graph = (f"fps={RATE/speed:.9f}:start_time=0:round=up:eof_action=pass,"
             f"scale={SIDE}:{SIDE}:flags=area")
    proc = subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-threads", "2", "-filter_threads", "1",
        "-protocol_whitelist", "file", "-format_whitelist", FORMATS,
        # Keep the frame straddling a seek between source PTS. The fps filter
        # drops pre-roll and samples the picture already visible at each tick.
        "-noaccurate_seek", "-ss", f"{seek:.9f}", "-i", str(path),
        "-map", "0:V:0", "-vf", graph, "-frames:v", str(count), "-threads:v", "1",
        "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1",
    ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=10)
    if len(proc.stdout) != count * SIDE * SIDE:
        raise ValueError("Incomplete opening video")
    return proc.stdout


def measure(project, track=1):
    """Measure mean absolute luma change below the cutaway track in a validated v2 edit.

    Activity includes light changes and camera motion. Cut boundaries and gaps
    supply no frame pairs. Only a measured result has a usable motion value.
    """
    result = dict(status="unknown", motion=0.0, cuts=0, samples=0)
    try:
        runs = _runs(project, integer(track, 1, 31, "track"))
        result["cuts"] = max(0, len(runs) - 1)
        change = pairs = 0
        size = SIDE * SIDE
        for clip, start, end in runs:
            first = math.ceil(start * RATE - 1e-9)
            count = math.ceil(end * RATE - 1e-9) - first
            if count <= 0:
                continue
            data = _pixels(clip, first / RATE, count)
            result["samples"] += count
            pairs += count - 1
            change += sum(abs(a-b) for a, b in zip(data, data[size:]))
        if pairs:
            result.update(status="measured", motion=change / (255 * size * pairs))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        # Missing media, unavailable tools and decode failures must not imply a still shot.
        pass
    return result
