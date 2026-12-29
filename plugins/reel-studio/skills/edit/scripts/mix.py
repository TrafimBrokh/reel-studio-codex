"""Mix timeline audio into a duration-locked 48 kHz stereo bus."""
from pathlib import Path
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


def mix(project, output, duck=False):
    """Return whether an audio stream was produced. Video dialogue keys optional ducking."""
    clips = project["clips"]
    total = round(max(c["at"]+c["duration"] for c in clips)*HZ)
    args, graph = [], []
    buses = {"voice": [], "bed": []}
    for c in clips:
        if c["kind"] not in ("video", "audio") or not c["volume"]:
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
                    "asetpts=N/SR/TB", f"volume={c['volume']}"]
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
    run(FF+args+["-filter_complex", ";".join(graph), "-map", "[mix]",
                 "-c:a", "pcm_s16le", str(output)])
    return True
