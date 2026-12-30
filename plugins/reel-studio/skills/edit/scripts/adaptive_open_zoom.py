"""Suggest one reversible opening punch-in on an otherwise unedited base shot."""
from hashlib import sha256
import json
import math

from project import BOUNDS, FRAME_RATES, integer, number, snap_clip, string


def _plain(clip):
    """Keep authored motion, grading, timing effects and masks untouched."""
    if clip.get("keyframes", []) != [] or any(clip.get(k) for k in (
            "maskPath", "locked", "speedCurve", "audioFx", "effects", "transform")):
        return False
    if clip.get("effect", "none") != "none" or clip.get("mask", "none") != "none":
        return False
    defaults = {k: v[0] for k, v in BOUNDS.items() if k != "volume"}
    defaults.update(speed=1, fadeIn=0, fadeOut=0)
    return all(type(clip.get(k, v)) in (int, float) and clip.get(k, v) == v
               for k, v in defaults.items())


def _proposal(project, at, duration, track):
    fps = project.get("fps", 30)
    if type(fps) is not int or fps not in FRAME_RATES:
        return None
    integer(track, 1, 31, "overlay track")
    number(at, 3, 5, "opening start")
    number(duration, 0, 2, "opening duration")
    first = math.ceil(at*fps - 1e-9)
    last = min(5*fps-1, math.floor((at+duration)*fps + 1e-9))
    ramp = round(.2*fps)
    if last-first < 2*ramp + math.ceil(.2*fps):
        return None

    base = None
    captions = []
    ids = set()
    for clip in project["clips"]:
        string(clip["id"], 128, "id")
        integer(clip["track"], 0, 31, "track")
        if clip["id"] in ids:
            return None
        ids.add(clip["id"])
        if clip["kind"] == "audio":
            continue
        t, length = snap_clip(clip, fps)
        start = round(t*fps)
        end = start + round(length*fps)
        if end <= first or start >= last:
            continue
        if clip["kind"] == "text" and clip.get("caption") is True:
            # The framing check includes active caption geometry. Moving,
            # replacing or retiming one invalidates its earlier safety check.
            if clip.get("keyframes") or clip.get("rotation"):
                return None
            captions.append([clip["id"], clip["track"], start, end, clip.get("text"),
                             float(clip.get("x", .5)), float(clip.get("y", .5)),
                             float(clip.get("scale", 1)), float(clip.get("fontSize", 64)),
                             clip.get("titleStyle")])
            continue
        # The complete move must lie on one uncovered base clip below the
        # proposed insert track. Never span a cut or animate an overlay.
        if (base is not None or clip["kind"] != "video" or not 0 <= clip["track"] < track
                or start > first or end < last or not _plain(clip)):
            return None
        base, origin, stop = clip, start, end
    if base is None:
        return None
    lane = str(base["track"])
    settings = project.get("trackSettings", {})
    state = settings.get(lane, settings.get(base["track"], {}))
    if state.get("hidden") or state.get("locked") or lane in map(str, project.get("lockedTracks", [])):
        return None

    # Match validated and raw clip defaults without exporting a media path.
    path = string(base["path"], 4096, "path")
    offset = number(base.get("offset", 0), 0, 86400, "offset")
    volume = number(base.get("volume", 1), 0, 2, "volume")
    identity = [fps, first, last, track, project.get("width", 1080), project.get("height", 1920),
                base["id"], base["track"], path, origin, stop, base.get("fit", "cover"),
                float(offset), float(volume), captions]
    signature = sha256(json.dumps(identity, allow_nan=False, sort_keys=True).encode()).hexdigest()
    keys = [dict(t=(frame-origin)/fps, scale=scale) for frame, scale in (
        (first, 1), (first+ramp, 1.05), (last-ramp, 1.05), (last, 1))]
    return dict(id=base["id"], keyframes=keys, signature=signature, track=track,
                at=first/fps, duration=(last-first)/fps)


def suggest(project, *, at, duration, track=1):
    """Inspect a validated project. Times are timeline seconds, keys are clip-local."""
    try:
        return _proposal(project, at, duration, track)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return None


def apply(project, proposal):
    """Recheck the proposal on the raw project with the same absolute media paths."""
    if not isinstance(proposal, dict):
        return False
    expected = suggest(project, at=proposal.get("at"), duration=proposal.get("duration"),
                       track=proposal.get("track"))
    if expected is None or proposal != expected:
        return False
    # Install newly generated points only. Keep unrelated raw fields and avoid
    # sharing mutable objects with the review report.
    clip = next(c for c in project["clips"] if c["id"] == expected["id"])
    clip["keyframes"] = expected["keyframes"]
    return True
