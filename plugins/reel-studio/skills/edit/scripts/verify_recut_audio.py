"""Measure the exported mix over matching volume edits. Evidence only, never a verdict."""
import math
from pathlib import Path
import re
import subprocess

import brief_report
import recut_plan


def _export(path, project):
    path = Path(path).expanduser()
    if path.is_symlink() or path.suffix.lower() != ".mp4":
        raise ValueError("Choose a local MP4 export without links")
    if not path.is_file():
        return None
    path = path.resolve(strict=True)
    info = brief_report._probe(path)
    if info["format"] != "mp4":
        raise ValueError("Expected an MP4 export")
    width, height = info["size"]
    recut_plan._check_export(project, dict(duration=info["seconds"],
                                           export=dict(width=width, height=height, fps=info["fps"])))
    return path if info["audio"] else None


def _levels(path, start, end):
    # Input-side duration bounds the samples entering astats. Its overall RMS
    # is the energy mean across channels, without downmixing out-of-phase sound.
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror", "-threads", "1",
           "-protocol_whitelist", "file", "-format_whitelist", "mov",
           "-ss", f"{start:.9f}", "-t", f"{end-start:.9f}", "-i", str(path),
           "-map", "0:a:0", "-vn", "-af",
           "aresample=48000,astats=measure_perchannel=none:measure_overall=Peak_level+RMS_level+Number_of_samples",
           "-f", "null", "-"]
    result = subprocess.run(cmd, check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    fields = re.findall(r"^\[Parsed_astats_\d+ @ [^\]]+\] (Peak level dB|RMS level dB|Number of samples): (\S+)$",
                        result.stderr.decode("utf-8", errors="replace"), re.MULTILINE)
    if len(fields) != 3 or len(dict(fields)) != 3:
        return None
    values = {key: float(value) for key, value in fields}
    if (not all(math.isfinite(value) for value in values.values())
            or abs(values["Number of samples"] - (end-start) * 48000) > 48):
        return None
    return dict(peakDbfs=round(values["Peak level dB"], 3), meanDbfs=round(values["RMS level dB"], 3))


def _windows(edits, previous, original, revised):
    fixes = {row["id"]: row for row in previous["fixes"]}
    old = {clip["id"]: clip for clip in original["clips"]}
    new = {clip["id"]: clip for clip in revised["clips"]}
    intervals = {}
    for edit in edits:
        key, clip = edit["fix"], edit["clip"]
        if key not in fixes or clip not in old or clip not in new:
            continue
        issue, before, after = fixes[key], old[clip], new[clip]
        if before["kind"] not in ("audio", "video") or before["volume"] == after["volume"]:
            continue
        # A fix can target multiple clips. Only their shared time is comparable.
        start, end = intervals.get(key, (0, previous["duration"]))
        if issue["start"] is not None:
            start, end = max(start, issue["start"]), min(end, issue["end"])
        for row in (before, after):
            start, end = max(start, row["at"]), min(end, row["at"] + row["duration"])
        intervals[key] = start, end
    return {key: span for key, span in intervals.items() if span[1] - span[0] >= .001}


def measure(before_path, after_path, plan, previous, original, revised):
    """Compare full MP4 exports on the approved windows. Missing evidence stays unknown."""
    edits = [edit for edit in plan["edits"] if edit["op"] == "volume"]
    if not edits or not before_path or not after_path:
        return {}
    windows = _windows(edits, previous, original, revised)
    if not windows:
        return {}
    try:
        before = _export(before_path, original)
        after = _export(after_path, revised)
        if not before or not after or before.samefile(after):
            return {}
    except (OSError, StopIteration, subprocess.SubprocessError):
        return {}
    evidence, cache = {}, {}
    for key, (start, end) in windows.items():
        try:
            if (start, end) not in cache:
                cache[start, end] = _levels(before, start, end), _levels(after, start, end)
            old, new = cache[start, end]
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if old and new:
            evidence[key] = dict(code="audio_levels", before=old, after=new, start=start, end=end)
    return evidence
