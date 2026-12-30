"""Apply a bounded list of numeric corrections to a copy of a v2 timeline."""
from copy import deepcopy

from project import BOUNDS, FPS, FRAME_RATES, frames, integer, number, snap_clip, string


_TRIMS = ("trim_start", "trim_end")
_LIMITS = {field: BOUNDS[field][1:] for field in ("opacity", "scale", "volume")}
_LIMITS.update(x=(0, 1), y=(0, 1))
_TRACK_IDS = {str(i): i for i in range(32)}


def _clip_id(value):
    if not string(value, 128, "clip ID").isprintable():
        raise ValueError("Use a printable clip ID")
    return value


def _track(value):
    if isinstance(value, str):
        value = _TRACK_IDS.get(value)
    return integer(value, 0, 31, "track")


def _locked_tracks(project):
    tracks = project.get("lockedTracks", [])
    settings = project.get("trackSettings", {})
    if not isinstance(tracks, list) or not isinstance(settings, dict):
        raise ValueError("Expected a list of locked tracks and a track settings object")
    locked = {_track(track) for track in tracks}
    for track, row in settings.items():
        if not isinstance(row, dict):
            raise ValueError("Expected a track settings object")
        if row.get("locked", False) is not False:
            locked.add(_track(track))
    return locked


def _scope(allowed_ids, clips):
    if allowed_ids is None:
        return set(clips)
    if not isinstance(allowed_ids, (list, tuple, set, frozenset)):
        raise ValueError("Supply a list or set of allowed clip IDs")
    scope = {_clip_id(value) for value in allowed_ids}
    if not scope or len(scope) != len(allowed_ids) or scope.difference(clips):
        raise ValueError("Select distinct, existing clips")
    return scope


def _trim(clip, op, seconds, fps):
    if any(clip.get(k) for k in ("keyframes", "fadeIn", "fadeOut", "speedCurve", "audioFx")):
        raise ValueError("Review trims with animation, fades, speed curves or audio effects manually")
    at, duration = snap_clip(clip, fps)
    remove = round(frames(number(seconds, 0, 86400, op), fps) * fps)
    remaining = round(duration * fps) - remove
    if remove < 1 or remaining < 1:
        raise ValueError("Trim at least one frame and leave at least one frame")
    # Keep both edges on the frame grid. A raw half-frame start can otherwise
    # round differently when the renderer adds the shortened duration to it.
    clip["at"] = at
    if op == "trim_start":
        clip["at"] = number((round(at * fps) + remove) / fps, 0, 86400, "at")
        if clip["kind"] in ("audio", "video"):
            speed = number(clip.get("speed", 1), .25, 4, "speed")
            offset = number(clip.get("offset", 0), 0, 86400, "offset")
            clip["offset"] = number(offset + remove / fps * speed, 0, 86400, "offset")
    clip["duration"] = remaining / fps


def _apply(clip, op, value, fps):
    if op in _TRIMS:
        _trim(clip, op, value, fps)
        return
    if op not in _LIMITS:
        raise ValueError("Unknown recut operation")
    if op == "volume" and clip["kind"] not in ("audio", "video"):
        raise ValueError("Set volume on audio or video clips")
    if op != "volume" and clip["kind"] == "audio":
        raise ValueError("Choose a visual clip for this operation")
    if any(op in key for key in clip.get("keyframes", [])):
        raise ValueError("Review animated values manually")
    clip[op] = number(value, *_LIMITS[op], op)


def _index(rows, fps):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a non-empty timeline")
    clips = {}
    for clip in rows:
        if not isinstance(clip, dict) or clip.get("kind") not in ("audio", "video", "image", "text"):
            raise ValueError("Expected a v2 clip")
        ident = _clip_id(clip.get("id"))
        if ident in clips:
            raise ValueError("Use unique clip IDs")
        integer(clip.get("track"), 0, 31, "track")
        if "at" not in clip or "duration" not in clip:
            raise ValueError("Supply clip start and duration")
        snap_clip(clip, fps)
        keys = clip.get("keyframes", [])
        if not isinstance(keys, list) or any(not isinstance(key, dict) for key in keys):
            raise ValueError("Expected a keyframe array of objects")
        clips[ident] = clip
    return clips


def apply_operations(project, operations, *, allowed_ids=None):
    """Return a deep copy with only the requested clips changed, without any I/O.

    Pass the raw project so locks and custom fields survive. The caller validates
    media separately. Each operation has exactly op, clip and value. Trims remove
    seconds from one edge, leaving other clips and markers on their original clock.
    """
    if not isinstance(operations, list) or not 1 <= len(operations) <= 64:
        raise ValueError("Supply 1 to 64 recut operations")
    if not isinstance(project, dict) or type(project.get("version")) is not int or project["version"] != 2:
        raise ValueError("Expected a Reel Studio v2 project")
    fps = project.get("fps", FPS)
    if type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError(f"Choose an integer fps from {FRAME_RATES}")
    locked = _locked_tracks(project)
    result = deepcopy(project)
    clips = _index(result.get("clips"), fps)
    scope = _scope(allowed_ids, clips)
    seen = set()
    for item in operations:
        if not isinstance(item, dict) or item.keys() != {"op", "clip", "value"}:
            raise ValueError("Each operation needs exactly op, clip and value")
        ident, op = _clip_id(item["clip"]), item["op"]
        if ident not in scope or not isinstance(op, str):
            raise ValueError("Choose an operation on a selected clip")
        if (ident, op) in seen:
            raise ValueError("Use each operation at most once per clip")
        seen.add((ident, op))
        clip = clips[ident]
        if (clip["track"] in locked or clip.get("locked", False) is not False
                or clip.get("effect") == "blur" or clip.get("adjustmentCache")):
            raise ValueError("Leave locked, blurred or cached adjustment clips unchanged")
        _apply(clip, op, item["value"], fps)
    return result
