"""Gain automation for a local bed, on the video's clock in seconds."""
from bisect import bisect_right
import math

from mix import HZ
from project import number

ATTACK = .10
RELEASE = .28
MAX_PHRASES = 200


def _phrases(dialogue, duration):
    """Keep the bed down during breaths shorter than one release and attack."""
    spans = []
    for pair in dialogue:
        if len(spans) == 10000:
            raise ValueError("Provide at most 10000 dialogue intervals")
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValueError("Use (start, end) pairs for dialogue")
        start = number(pair[0], 0, duration, "dialogue start")
        end = number(pair[1], start, duration, "dialogue end")
        if start == end:
            raise ValueError("Dialogue intervals must have positive length")
        spans.append((start, end))
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1] + RELEASE + ATTACK:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    if len(merged) > MAX_PHRASES:
        raise ValueError(f"Group dialogue into at most {MAX_PHRASES} phrases")
    return merged


def build_envelope(duration, climax, dialogue=(), *, bed_db=-18.0, accent_db=4.0, duck_db=8.0):
    """Return ordered {time, db} points relative to the recording. None means silence.

    Climax and dialogue (start, end) pairs are absolute video seconds. The accent
    and duck are positive dB amounts added and subtracted from the bed level.
    Speech takes precedence even at the climax. The accent must fit below
    or at unity gain. The bed settles 3 dB lower before the closing fade.
    """
    number(duration, .001, 86400, "duration")
    number(climax, 1/HZ, duration-2/HZ, "climax")
    number(bed_db, -80, 0, "bed gain")
    number(accent_db, 0, 12, "accent")
    number(duck_db, 0, 40, "duck")
    if bed_db + accent_db > 0:
        raise ValueError("Bed gain plus accent must not exceed 0 dB")

    # Leave space for both fades even on a single shot or a very late reveal.
    opening = min(.12, climax * .25)
    rise = min(1.8, climax * .6)
    fall = min(.8, (duration - climax) * .45)
    closing = duration - min(.9, (duration - climax) * .4)
    settle = closing - min(1.2, (duration - climax) * .1)
    duck = {0: 0, duration: 0}
    for start, end in _phrases(dialogue, duration):
        if not duck_db:
            break
        # Don't bring the bed back up partway through its final fade.
        if start - ATTACK > opening:
            duck[start - ATTACK] = 0
        else:
            duck[0] = duck_db
        duck[start] = duck[end] = duck_db
        if end + RELEASE < closing:
            duck[end + RELEASE] = 0
        else:
            duck[duration] = duck_db
            break

    # A clip of N samples ends on index N-1. Retain the duration mark too
    # so extending the clip in the editor won't unmute the tail.
    last = round(duration*HZ) - 1
    changes = sorted(duck)
    times = set(changes) | {opening, climax-rise, climax, climax+fall, settle, closing}
    times.add(last/HZ)
    points = []
    for t in sorted(times):
        db = None
        if 0 < round(t*HZ) < last:
            i = bisect_right(changes, t)
            a, b = changes[i-1], changes[i]
            reduction = duck[a] + (duck[b]-duck[a]) * (t-a)/(b-a)
            accent = max(0, 1 - abs(t-climax)/(rise if t < climax else fall))
            outro = min(1, max(0, (t-settle)/(closing-settle)))
            fade = min(1, t/opening, (duration-t)/(duration-closing))
            db = bed_db + accent_db*accent - reduction - 3*outro + 20*math.log10(fade)
        points.append({"time": t, "db": db})
    return points


def keyframes(points):
    """Convert dB points to absolute linear gains for per-sample timeline mixing."""
    if not 2 <= len(points) <= 4*MAX_PHRASES + 9:
        raise ValueError("Invalid gain curve length")
    keys = []
    for point in points:
        t = number(point["time"], 0, 86400, "gain time")
        if (not keys and t != 0) or (keys and t <= keys[-1]["t"]):
            raise ValueError("Gain times must increase from zero")
        db = point["db"]
        volume = 0 if db is None else 10**(number(db, -1000, 0, "gain")/20)
        keys.append({"t": t, "volume": volume})
    return keys
