"""Plan frame-aligned multicamera cuts from turns on the primary audio clock."""
import json

import speakers
from captions import FPS
from project import number
from reel import local


def speaker_id(value):
    if type(value) is int and value > 0:
        return str(value)
    if isinstance(value, str) and 0 < len(value.strip()) <= 64:
        return value.strip()
    raise ValueError("Each speaker needs a positive integer or a nonempty label up to 64 characters")


def turns(rows, total, mapping, cameras, fallback):
    """Accept speakers.json or bare diarization rows. Compare times before snapping."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty array of speaker turns")
    result, assigned = [], {}
    last = 0
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Expected an object for turn {i}")
        start = number(row.get("start"), 0, (total+1)/FPS, f"Turn {i} start")
        end = number(row.get("end"), 0, (total+1)/FPS, f"Turn {i} end")
        if not last <= start < end:
            raise ValueError(f"Check turn {i}. Use positive durations in order without overlap.")
        last = end
        label = speaker_id(row.get("speaker"))
        angle = mapping.get(label, fallback)
        if not mapping and label.isascii() and label.isdecimal():
            default = int(label)-1
            if default == 0 or default in cameras:
                angle = default
        assigned[label] = angle
        a, b = round(start*FPS), min(total, round(end*FPS))
        if a < b:
            result.append((a, b, angle))
    if not result:
        raise ValueError("No speaker turns cover a video frame")
    return result, assigned


def append_shot(shots, start, end, angle):
    if start >= end:
        return
    if shots and shots[-1][2] == angle and shots[-1][1] == start:
        start = shots.pop()[0]
    shots.append((start, end, angle))


def plan(events, total, cameras, fallback, minimum, hold):
    """Join nearby words, crop to sync coverage, then suppress short cutaways."""
    covered = []

    def show(a, b, angle):
        if a >= b:
            return
        if not angle:
            append_shot(covered, a, b, 0)
            return
        _, _, start, stop = cameras[angle]
        append_shot(covered, a, min(b, start), 0)
        append_shot(covered, max(a, start), min(b, stop), angle)
        append_shot(covered, max(a, stop), b, 0)

    last, previous = 0, fallback
    for a, b, angle in events:
        show(last, a, previous if a-last <= hold else fallback)
        show(a, b, angle)
        last, previous = b, angle
    show(last, total, previous if total-last <= hold else fallback)

    shots = []
    for a, b, angle in covered:
        if b-a < minimum:
            # Stay with the previous camera only if it still has footage.
            prior = shots[-1][2] if shots else 0
            angle = prior if prior and cameras[prior][3] >= b else 0
        append_shot(shots, a, b, angle)
    return [shot for shot in shots if shot[2]]


def speaker_schedule(args, source, media, total, cameras):
    def checked_angle(value):
        angle = int(value)
        if angle != 0 and angle not in cameras:
            raise ValueError(f"Unknown camera angle {angle}. Use 0 for primary.")
        return angle

    mapping = {}
    for label, angle in args.speaker_angle or []:
        label = speaker_id(label)
        if label in mapping:
            raise ValueError(f"Duplicate angle assignment for speaker {label}")
        mapping[label] = checked_angle(angle)
    fallback = checked_angle(args.fallback_angle or 0)
    minimum = round(number(.6 if args.min_shot is None else args.min_shot, 1/FPS, 86400, "min-shot")*FPS)
    hold = round(number(.4 if args.hold_gap is None else args.hold_gap, 0, 86400, "hold-gap")*FPS)
    if args.auto_speakers:
        if not media["audio"]:
            raise ValueError("Automatic speaker estimates need audio on the primary camera")
        rows = speakers.entries(local(args.srt), media["duration"], False)
        speakers.estimate(rows, speakers.features(source, rows), args.auto_speakers)
    else:
        rows = json.loads(local(args.speakers).read_text(encoding="utf-8-sig"))
    events, assigned = turns(rows, total, mapping, cameras, fallback)
    shots = plan(events, total, cameras, fallback, minimum, hold)
    report = dict(estimated=bool(args.auto_speakers), speakerAngles=assigned,
                  fallbackAngle=fallback, minShotSeconds=minimum/FPS, holdGapSeconds=hold/FPS,
                  overlayShots=len(shots))
    return shots, report
