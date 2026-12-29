"""Mix timeline audio into a duration-locked 48 kHz stereo bus."""
from pathlib import Path
import tempfile
from project import media_info
from reel import FF, run

HZ = 48000


def tempo(speed):
    filters = []
    while speed < .5:
        filters.append("atempo=0.5")
        speed *= 2
    while speed > 2:
        filters.append("atempo=2")
        speed /= 2
    if speed != 1:
        filters.append(f"atempo={speed}")
    return filters


def volume_filter(clip):
    """Interpolate sparse clip gain at 48 kHz, after speed changes and before delay."""
    points = {0: clip["volume"]}
    for key in clip.get("keyframes", ()):
        if "volume" in key:
            points[round(key["t"] * HZ)] = key["volume"]
    if not any(points.values()):
        return None
    if len(set(points.values())) == 1:
        return f"volume={points[0]}"
    times = sorted(points)

    def envelope(lo, hi):
        # A balanced conditional limits parser depth and per-sample work on long curves.
        if lo == hi:
            a = times[lo]
            if lo + 1 == len(times):
                return str(points[a])
            b = times[lo + 1]
            return f"({points[a]}+({points[b]}-{points[a]})*(n-{a})/{b-a})"
        mid = (lo + hi + 1) // 2
        return f"if(lt(n,{times[mid]}),{envelope(lo, mid-1)},{envelope(mid, hi)})"

    return f"aeval=exprs='val(ch)*{envelope(0, len(times)-1)}':c=same"


def mix(project, output, duck=False):
    """Return whether an audio stream was produced. Video dialogue keys optional ducking."""
    clips = project["clips"]
    total = round(max(c["at"]+c["duration"] for c in clips)*HZ)
    args, graph = [], []
    buses = {"voice": [], "bed": []}
    for c in clips:
        if c["kind"] not in ("video", "audio"):
            continue
        gain = volume_filter(c)
        if gain is None:
            continue
        if not media_info(Path(c["path"]))["audio"]:
            continue
        i = sum(map(len, buses.values()))
        buses["voice" if c["kind"] == "video" or c.get("role") == "voice" else "bed"].append(f"[clip{i}]")
        args += ["-ss", str(c["offset"]), "-t", str(c["duration"]*c["speed"]),
                 "-protocol_whitelist", "file", "-i", c["path"]]
        samples = round(c["duration"]*HZ)
        filters = ["aresample=48000:async=1:first_pts=0",
                   "aformat=sample_fmts=fltp:channel_layouts=stereo"]
        filters += tempo(c["speed"])
        filters += [f"apad=whole_len={samples}", f"atrim=end_sample={samples}",
                    "asetpts=N/SR/TB", gain]
        if c["fadeIn"]:
            filters.append(f"afade=t=in:d={c['fadeIn']}")
        if c["fadeOut"]:
            filters.append(f"afade=t=out:st={max(0,c['duration']-c['fadeOut'])}:d={c['fadeOut']}")
        filters.append(f"adelay={round(c['at']*HZ)}S:all=1")
        graph.append(f"[{i}:a:0]"+",".join(filters)+f"[clip{i}]")
    active = []
    for name, labels in buses.items():
        if labels:
            active.append(f"[{name}]")
            graph.append("".join(labels)+f"amix=inputs={len(labels)}:normalize=0,"
                         f"apad=whole_len={total},atrim=end_sample={total}[{name}]")
    if not active:
        return False
    if duck and len(active) == 2:
        graph += ["[voice]asplit=2[dialog][key]",
                  "[bed][key]sidechaincompress=threshold=0.025:ratio=6:attack=15:release=280[ducked]"]
        active = ["[dialog]", "[ducked]"]
    graph.append("".join(active)+f"amix=inputs={len(active)}:normalize=0,"
                 f"alimiter=limit=0.94:latency=1:level=0,apad=whole_len={total},"
                 f"atrim=end_sample={total}[mix]")
    # Keep dense automation curves out of the system argument-size limit.
    with tempfile.TemporaryDirectory() as work:
        script = Path(work)/"mix.ffgraph"
        script.write_text(";".join(graph), encoding="utf-8")
        run(FF+args+["-filter_complex_script", str(script), "-map", "[mix]",
                     "-c:a", "pcm_s16le", str(output)])
    return True
