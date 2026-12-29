"""Shared frame clock and local Vision analysis for single-source edits."""
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

from project import media_info, validate
from reel import FF, local, run


def shot(video, start, duration, fps):
    source = local(video)
    meta = media_info(source)
    if meta["kind"] != "video":
        raise ValueError("Select a video source")
    if not 0 <= start < meta["duration"]:
        raise ValueError("Start time falls outside the video")
    available = meta["duration"] - start
    if duration is None:
        duration = available
    if not .5/fps <= duration <= available + .5/fps:
        raise ValueError("Duration must fit the source")
    count = round(duration*fps)
    if not 2 <= count <= 36000:
        raise ValueError("Select a continuous shot of 2 to 36,000 frames")
    info = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                "-select_streams", "V:0", "-show_entries", "stream=sample_aspect_ratio",
                "-of", "csv=p=0", str(source)]).stdout.strip().split(",")[0]
    if info not in ("1:1", "0:1", "N/A", ""):
        raise ValueError("Convert anamorphic footage to square pixels before tracking")
    return dict(id="shot", kind="video", track=0, path=str(source), fit="contain",
                offset=start, at=0, duration=count/fps), (meta["width"], meta["height"])


def decode(clip, fps):
    return FF + ["-xerror", "-ss", str(clip["offset"]), "-protocol_whitelist", "file",
                 "-i", clip["path"], "-map", "0:V:0", "-an", "-frames:v", str(round(clip["duration"]*fps)),
                 "-vf", f"fps={fps}:start_time=0:round=up,tpad=stop_mode=clone:stop=2"]


def analyze(name, clip, size, fps, options=(), stride=1):
    """Bound analysis resolution and stream frames directly from FFmpeg to Vision."""
    ratio = min(1, 960/max(size))
    w, h = (max(1, round(d*ratio)) for d in size)
    command = decode(clip, fps)
    if stride > 1:
        command[-1] += f",trim=end_frame={round(clip['duration']*fps)},select=not(mod(n\\,{stride}))"
    command[-1] += f",scale={w}:{h},setsar=1"
    command += ["-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as logs:
        worker = str(Path(folder)/"vision")
        run(["xcrun", "swiftc", "-O", str(Path(__file__).with_suffix(".swift")),
             str(Path(__file__).with_name(name+".swift")), "-o", worker])
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=logs) as decoder:
            try:
                result = subprocess.run([worker, str(w), str(h), *map(str, options)],
                                        stdin=decoder.stdout, capture_output=True, text=True)
            finally:
                decoder.stdout.close()
            if result.returncode:
                raise ValueError(result.stderr.strip()[-1000:] or "Vision analysis failed")
            if decoder.wait():
                logs.seek(0)
                raise ValueError(logs.read().decode(errors="replace")[-1000:])
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    expected = math.ceil(round(clip["duration"]*fps)/stride)
    if len(rows) != expected:
        raise ValueError(f"Expected {expected} samples, decoded {len(rows)}")
    return rows


def destination(target):
    folder = target.expanduser().absolute()
    if folder.exists() or folder.is_symlink():
        raise ValueError("Choose a new output directory")
    folder.parent.mkdir(parents=True, exist_ok=True)
    return folder


def save(folder, target, project, report):
    validate(project, folder)
    for clip in project["clips"]:
        if clip.get("path") and Path(clip["path"]).is_absolute():
            clip["path"] = os.path.relpath(clip["path"], target.resolve())
    for name, data in [("project", project), ("analysis", report)]:
        (folder/f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, allow_nan=False,
                                                      indent=2)+"\n", encoding="utf-8")
    target.mkdir()
    for path in folder.iterdir():
        os.link(path, target/path.name)
    print(target/"project.json")
