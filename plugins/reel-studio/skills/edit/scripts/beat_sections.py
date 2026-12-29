"""Estimate section boundaries and cutting instructions from local beat measurements."""
import math
import re
from statistics import fmean, median

# A zero stride holds a single shot. Keep the vocabulary deliberately small and
# reject unknown instructions so an editor can review what was understood.
PARTS = {
    "chorus": r"chorus(?:es)?|refrains?|припев\w*",
    "verse": r"verses?|куплет\w*",
    "drop": r"drops?|дроп\w*",
    "repeat": r"repeats?|repeated sections?|повтор\w*",
}
LAST = r"(?:last|final)\s+(?:accent|hit|beat)|последн\w*\s+(?:акцент|удар|бит|дол)\w*"


class InstructionError(ValueError):
    """The local pace vocabulary could not resolve a phrase."""


def instructions(text, meter):
    if not isinstance(text, str) or len(text) > 1000:
        raise InstructionError("Use up to 1000 characters for beat instructions.")
    rules = {}
    text = text.casefold().replace("ё", "е")
    finish = bool(re.search(LAST, text))
    if finish and re.search(r"\b(?:не (?:заканч|заверш|обрез)\w*|never|don't|do not)\b", text):
        raise InstructionError("Omit the last-accent instruction to keep the full recording.")
    patterns = [
        (0, r"hold|no cuts?|keep one shot|держ\w*|удерж\w*|без склеек|не рез\w*|не реж\w*"),
        (meter, r"downbeats?|each bar|every bar|сильн\w* дол\w*|по такт\w*|кажд\w* такт\w*"),
        (2, r"other beat|second|half as often|half as frequently|втор\w*|две|вдвое реже|через долю"),
        (3, r"third|трет\w*|три"),
        (4, r"fourth|четверт\w*|четыре"),
        (8, r"eighth|восьм\w*|восемь"),
        (4, r"less (?:often|frequently)|slower|реже|редко|медленнее"),
        (1, r"(?:every|each)(?: single)? (?:beat|hit|accent)|кажд\w* (?:бит|удар|дол|акцент)\w*|чаще|faster"),
    ]
    for clause in re.split(r"[,;.!?\n]|\b(?:and|then|but|и|а|затем)\b", text):
        if not clause.strip():
            continue
        names = [name for name, expr in PARTS.items() if re.search(r"\b(?:"+expr+r")\b", clause)]
        numeric = re.search(r"\b(\d+)(?:st|nd|rd|th|-[юяй])?\b", clause)
        value = next((v for v, pattern in patterns if re.search(r"\b(?:"+pattern+r")\b", clause)), None)
        if numeric:
            if re.search(r"\b(?:seconds?|секунд\w*|frames?|кадр\w*)\b", clause):
                raise InstructionError("Use beat counts for section rules.")
            value = int(numeric[1])
            if not 1 <= value <= 64:
                raise InstructionError("Choose a stride from 1 to 64 beats or use hold.")
        if value is None and re.search(LAST, clause):
            continue
        if len(names) > 1 or value is None:
            raise InstructionError("Give one pace per clause, e.g. 'chorus every beat, verse every 4, hold drop'.")
        rules[names[0] if names else "all"] = value
    return rules, finish


def _distance(left, right):
    """Compare bar loudness, bass balance, sustain and the within-bar accent pattern."""
    level, bass, sustain, pattern = left
    other, low, fill, rhythm = right
    return max(abs(math.log2(level/other)), 2*abs(bass-low), 2*abs(sustain-fill),
               .8*fmean(abs(a-b) for a, b in zip(pattern, rhythm)))


def _mean(bars):
    return (*[fmean(b[i] for b in bars) for i in range(3)],
            tuple(map(fmean, zip(*(b[3] for b in bars)))))


def sections(levels, pulses, meter, hop):
    """Choose bar phase from recurring strong attacks. Group similar adjacent bars."""
    indices = [round(t/hop) for t in pulses]
    peaks = [[max(band[i:i+7], default=0) for i in indices] for band in levels]
    scale = [max(1, max(p)) for p in peaks]
    attacks = [max(.0001, .6*lo/scale[0]+.4*hi/scale[1]) for lo, hi in zip(*peaks)]
    # Normalize within each bar. Loud sections should not dominate the phase.
    phases = [[] for _ in range(meter)]
    for i in range(0, len(pulses)-meter+1, meter):
        block = attacks[i:i+meter]
        for group, value in zip(phases, block):
            group.append(value/max(block))
    scores = [fmean(group) if group else 0 for group in phases]
    phase = scores.index(max(scores))
    if len(phases[phase]) < 2 or max(scores) < median(scores)*1.12:
        phase = 0
    starts = list(range(phase, len(indices), meter))
    # Use full bars as evidence. Attach pickups and short tails to their neighbors.
    bars = []
    for i in starts:
        if i+meter > len(indices) and bars:
            break
        first = indices[i]
        last = indices[i+meter] if i+meter < len(indices) else len(levels[0])
        if i+meter == len(indices) and len(indices) > 1:
            last = min(last, indices[-1] + round(median(b-a for a, b in zip(indices, indices[1:]))))
        rms = [math.sqrt(fmean(v*v for v in band[first:last])) for band in levels]
        hits = attacks[i:i+meter]
        energy = max(.0001, sum(rms))
        peak = sum(max(p[i:i+meter]) for p in peaks)
        bars.append((energy, rms[0]/energy, energy/max(1, peak),
                     tuple(v/fmean(hits) for v in hits)))

    # Keep abrupt changes. For smaller changes, require contrast on both sides
    # of the boundary to reduce sensitivity to isolated weak beats.
    edges = [0]
    for i in range(1, len(bars)):
        delta = _distance(bars[i-1], bars[i])
        if delta >= .55 or (delta >= .37 and
                            _distance(_mean(bars[max(0, i-2):i]), _mean(bars[i:i+2])) >= .34):
            edges.append(i)
    edges.append(len(bars))
    profiles = [_mean(bars[a:b]) for a, b in zip(edges, edges[1:])]
    low, high = min(p[0] for p in profiles), max(p[0] for p in profiles)
    # Match non-adjacent passages independently of location or song form.
    matches = [next((j for j in range(k-1) if _distance(profiles[j], p) < .24), None)
               for k, p in enumerate(profiles)]
    recurring = {n for i, j in enumerate(matches) if j is not None for n in (i, j)}
    parts = []
    for k, profile in enumerate(profiles):
        start = starts[edges[k]] if k else 0
        stop = starts[edges[k+1]] if k+1 < len(profiles) else len(pulses)
        match = matches[k]
        role, basis = "steady", "uncertain"
        if high >= low*1.26:
            role = "chorus" if profile[0] >= math.sqrt(low*high) else "verse"
            basis = "energy"
        elif 0 < len(recurring) < len(profiles):
            # For similar levels use recurring rhythmic or tonal contrast.
            role = "chorus" if k in recurring else "verse"
            basis = "recurrence"
        drop = k > 0 and profile[0] >= 1.65*profiles[k-1][0]
        part = dict(kind=role, basis=basis, startBeat=start, endBeat=stop, drop=drop,
                    energy=round(profile[0]/high, 4))
        if match is not None:
            part["repeatOf"] = match+1
        parts.append(part)
    return starts, parts


def plan(levels, pulses, seconds, fps, meter=4, prompt="", finish=False, hop=.01):
    """Return a frame-exact edit plus inspectable, clip-relative analysis."""
    rules, end_requested = instructions(prompt, meter)
    starts, parts = sections(levels, pulses, meter, hop)
    total = math.floor(seconds*fps+.5+1e-8)
    finish = finish or end_requested
    if finish:
        # Keep the frame containing the attack so the final hit remains audible.
        total = min(total, math.floor(pulses[-1]*fps+1e-8)+1)
    points, seen = [0], {"all"}
    guard = max(1, round(.12*fps))
    for part in parts:
        first, stop = part["startBeat"], part["endBeat"]
        tags = [part["kind"]]
        if part["drop"]:
            tags.insert(0, "drop")
        if "repeatOf" in part:
            tags.insert(0, "repeat")
        seen.update(tags)
        default = 4 if part["kind"] == "verse" else 1
        stride = next((rules[t] for t in tags + ["all"] if t in rules), default)
        part.update(start=pulses[first] if first else 0, end=pulses[stop] if stop < len(pulses) else total/fps,
                    stride=stride)
        # A pickup belongs to the first shot. Anchor subsequent cuts to bar one.
        anchor = max(first, starts[0])
        cuts = range(anchor, stop, stride) if stride else ([first] if first else [])
        for i in cuts:
            frame = math.floor(pulses[i]*fps+.5+1e-8)
            if min(frame-points[-1], total-frame) >= guard:
                points.append(frame)
    return points + [total], dict(
        pulses=pulses, cutFrames=points[1:], meter=meter, downbeats=[pulses[i] for i in starts],
        sections=parts, rules=rules, unmatched=sorted(set(rules)-seen), endOnAccent=finish,
        endFrame=total, lastAccent=pulses[-1])
