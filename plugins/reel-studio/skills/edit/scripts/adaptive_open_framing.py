"""Conservative local framing evidence for a proposed centered speaker zoom."""
from pathlib import Path
import subprocess
import tempfile

from PIL import Image

import talking_vision
from talking_check import _face


def _sample(clip, seconds, path):
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
        "-ss", f"{seconds:.9f}", "-i", str(clip["path"]), "-map", "0:V:0",
        "-an", "-sn", "-dn", "-frames:v", "1",
        "-vf", "scale=960:960:force_original_aspect_ratio=decrease,setsar=1",
        str(path),
    ], check=True, timeout=12, capture_output=True)
    with Image.open(path) as image:
        return image.size


def _caption_bands(project, proposal):
    """Reserve each active title for the entire move, even between samples."""
    from compositor import _text
    start = proposal["at"]
    end = start + proposal["duration"]
    for c in project["clips"]:
        if c["kind"] != "text" or c["at"] >= end or c["at"] + c["duration"] <= start:
            continue
        if c.get("keyframes") or c.get("rotation"):
            raise ValueError("Cannot bound a moving or rotated caption")
        # The renderer rasterizes at double resolution. Allow extra breathing
        # room around the complete wrapped title including shadow and stroke.
        height = _text(c, project["width"])[2][1]
        radius = height * c.get("scale", 1) / (2 * project["height"]) + .03
        yield c.get("y", .5) - radius, c.get("y", .5) + radius


def _framing(row, size, aspect, fit, peak, bands):
    # Check the uncropped source first, so a crop cannot hide a second face.
    status, issue = _face(row)
    if status == "unknown":
        return "unknown"
    if status != "visible" or issue == "near_edge":
        return "unsafe"
    face = row["faces"][0]
    ratio = size[0] / size[1] / aspect
    sy = (max if fit == "cover" else min)(1, 1 / ratio)
    sx = sy * ratio
    if face["w"] * face["h"] * sx * sy < .02:
        return "unsafe"
    # Project source bounds into the canvas at the tightest proposed crop.
    for axis, length, scale in (("x", "w", sx), ("y", "h", sy)):
        lo = .5 + (face[axis] - .5) * scale * peak
        hi = lo + face[length] * scale * peak
        if lo < .08 or hi > .92 or abs((lo + hi) / 2 - .5) > .2:
            return "unsafe"
        if axis == "y":
            top = min(lo, .5 + (face["y"] - .5) * sy)
            bottom = max(hi, .5 + (face["y"] + face["h"] - .5) * sy)
            if any(top <= b and bottom >= a for a, b in bands):
                return "unsafe"
    return "clear"


def check(project, proposal):
    """Return clear only for three independent, single-face timeline samples."""
    try:
        clip = next(c for c in project["clips"] if c["id"] == proposal["id"])
        if (clip["kind"] != "video" or clip.get("keyframes") or clip.get("maskPath")
                or clip.get("mask", "none") != "none" or clip.get("scale", 1) != 1
                or clip.get("rotation", 0) or clip.get("opacity", 1) != 1
                or clip.get("x", .5) != .5 or clip.get("y", .5) != .5
                or project.get("trackSettings", {}).get(str(clip["track"]), {}).get("hidden")):
            return "unknown"
        fps = project["fps"]
        start = proposal["at"] - clip["at"]
        end = start + proposal["duration"]
        length = round(proposal["duration"] * fps)
        if (length < 3 or start < clip.get("fadeIn", 0) - 1e-8
                or end > clip["duration"] - clip.get("fadeOut", 0) + 1e-8):
            return "unknown"
        peak = max((key["scale"] for key in proposal.get("keyframes", [])), default=1.05)
        if not 1 <= peak <= 5:
            return "unknown"
        aspect = project["width"] / project["height"]
        bands = list(_caption_bands(project, proposal))
        with tempfile.TemporaryDirectory() as folder:
            paths, sizes = [], []
            for tick in (0, length // 2, length - 1):
                seconds = clip.get("offset", 0) + (start + tick / fps) * clip.get("speed", 1)
                path = Path(folder) / f"{tick}.png"
                sizes.append(_sample(clip, seconds, path))
                paths.append(path)
            rows = talking_vision.detect_faces(paths)
        if not isinstance(rows, list) or len(rows) != 3:
            return "unknown"
        states = [_framing(row, size, aspect, clip.get("fit", "cover"), peak, bands)
                  for row, size in zip(rows, sizes)]
        return "unknown" if "unknown" in states else "unsafe" if "unsafe" in states else "clear"
    except (ImportError, KeyError, TypeError, ValueError, ArithmeticError, StopIteration, OSError,
            RuntimeError, subprocess.SubprocessError):
        return "unknown"
