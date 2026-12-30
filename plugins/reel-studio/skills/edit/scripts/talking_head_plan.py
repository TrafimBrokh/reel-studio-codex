"""Plan conservative, word-locked cutaways on a validated local timeline."""
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
import math
import re

from project import frames
from adaptive_opening import apply_opening, choose, propose
from talking_head_words import match_keywords


def identity(path):
    """Treat aliases and hard links to the same recording as one asset."""
    path = Path(path).resolve()
    try:
        info = path.stat()
    except FileNotFoundError:
        return path
    return info.st_dev, info.st_ino


def candidates(words, shots, fps):
    # Compile a single vocabulary for the whole library. A filename can suggest
    # a keyword, but never counts as a visual observation.
    evidence = defaultdict(list)
    for shot in shots:
        name = Path(shot["path"]).stem
        visual = set(shot.get("labels", []) + shot.get("actions", []))
        if shot.get("description"):
            visual.add(shot["description"])
        for field in sorted(visual | {name} | set(re.findall(r"[^\W_]+", name))):
            evidence[field].append((shot, "visual" if field in visual else "filename"))
    seen = set()
    for hit in match_keywords(words, list(evidence)):
        start = round(frames(hit["start"], fps)*fps)
        for shot, source in evidence[hit["keyword"]]:
            key = start, shot["id"], source
            if key in seen:
                continue
            seen.add(key)
            yield start, hit, shot, source


def interleave(rows, fps, rapid, intimate):
    """Take a strong option from every time window before revisiting busy windows."""
    slots = defaultdict(list)
    for row in rows:
        at = row[0]/fps
        span = .8 if rapid and at < 7 else (6 if intimate else 3)
        slots[(math.floor((at-3)/span), span)].append(row)
    ranked = []
    for group in slots.values():
        group.sort(key=lambda r: (r[3] != "visual", -r[1]["score"], r[0], r[2]["id"]))
        ranked.extend(enumerate(group))
    for _, row in sorted(ranked, key=lambda pair: (pair[0], pair[1][0])):
        yield row


def union(spans):
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(b, merged[-1][1])
        else:
            merged.append((a, b))
    return merged


def plan(project, words, scenes, report, *, track=1, rapid=False, intimate=False,
         adaptive=False, faces=True):
    """Use seconds at the boundary, integer frames for all placement decisions."""
    clips, fps = project["clips"], project["fps"]
    settings = project.get("trackSettings", {}).get(str(track), {})
    if settings.get("hidden") or (settings.get("solo") and not any(c["track"] == track for c in clips)):
        raise ValueError("Choose a visible cutaway track without an inactive solo setting")
    total = max(round((c["at"]+c["duration"])*fps) for c in clips)
    ids = {c["id"] for c in clips}
    used = {identity(c["path"]) for c in clips if c["kind"] == "video"}
    blocked, existing = [], []
    for c in clips:
        a, b = round(c["at"]*fps), round((c["at"]+c["duration"])*fps)
        if c["kind"] in ("video", "image") and c["track"] >= track and not c.get("karaoke"):
            existing.append((a, b))
        if (c["kind"] == "text" or c.get("karaoke")) and c["track"] < track:
            blocked.append((a, b))
    occupied = union(existing)
    fraction = .25 if intimate else .5
    remaining = math.floor(total*fraction) - sum(b-a for a, b in occupied)
    minimum = math.ceil(.5*fps)
    inserted, cues, serial = [], [], 0
    aliases = {}
    rows = candidates(words, scenes, fps)
    early, pair = None, []
    if adaptive:
        rows = list(rows)
        early, pair = choose(project, words, rows, used, identity, track, rapid, intimate,
                             total, occupied, remaining)
        report["opening"] = early
        rapid = rapid and not intimate
    ranked = interleave(rows, fps, rapid, intimate)
    if pair:
        # Resolve the selected pair first so a later, lower-ranked cue cannot
        # consume its file or the precise frame where its word is spoken.
        priority = {item: i for i, item in enumerate(pair)}
        ranked = sorted(ranked, key=lambda row: priority.get((row[0], row[2]["id"], row[3]), 2))
    for start, hit, shot, source in ranked:
        record = dict(at=start/fps, wordAt=hit["start"], text=hit["text"],
                      keyword=hit["keyword"], scene=shot["id"], evidence=source)
        cues.append(record)
        path = shot["path"]
        if path not in aliases:
            aliases[path] = identity(path)
        if start < 3*fps or start >= total-fps:
            record["skip"] = "speaker bookend"
            continue
        if early and start < 5*fps and (early["mode"] == "calm" or
                                      (pair and (start, shot["id"], source) not in pair)):
            record["skip"] = "adaptive speaker hold"
            continue
        if aliases[path] in used:
            record["skip"] = "used path"
            continue
        if remaining < minimum:
            record["skip"] = "coverage budget"
            continue
        auto_fast = bool(pair) and start < 5*fps
        fast = auto_fast or (rapid and start < 7*fps)
        gap = 0 if fast else fps
        pos = bisect_left(occupied, (start,))
        if pos and occupied[pos-1][1]+gap > start:
            record["skip"] = "spacing"
            continue
        stop = total-fps
        if auto_fast:
            if start == pair[0][0]:
                stop = min(stop, pair[1][0], start+remaining-minimum)
            else:
                stop = min(stop, 5*fps)
        if pos < len(occupied):
            next_start = occupied[pos][0]
            stop = min(stop, next_start-(0 if rapid and next_start < 7*fps else fps))
        for a, b in blocked:
            if b > start:
                stop = min(stop, a)
        a, b = shot["start"], shot["end"]
        count = min(stop-start, remaining, math.floor((b-a)*fps+1e-8),
                    round((.8 if fast else 1.5)*fps))
        if count < minimum:
            record["skip"] = "no room"
            continue
        duration = count/fps
        offset = max(a, min(b-duration, shot.get("at", (a+b)/2)-duration/2))
        while f"broll-{serial}" in ids:
            serial += 1
        key = f"broll-{serial}"
        ids.add(key)
        used.add(aliases[path])
        occupied.insert(pos, (start, start+count))
        remaining -= count
        inserted.append(dict(id=key, kind="video", path=path, track=track, at=start/fps,
                             duration=duration, offset=offset, fit="cover", volume=0))
        record.update(clip=key, duration=duration, offset=offset)
    # This measures timeline occupancy only. A speaker may be absent from the
    # underlying video and an existing insert may itself contain a face.
    gaps, cursor = [], 0
    for a, b in occupied + [(total, total)]:
        if a-cursor > 8*fps:
            gaps.append(dict(at=cursor/fps, duration=(a-cursor)/fps))
        cursor = b
    count = sum(round(c["duration"]*fps) for c in inserted)
    report.update(mode="talking-head", inserted=len(inserted), rapidOpening=rapid,
                  intimate=intimate, cues=sorted(cues, key=lambda c: c["at"]),
                  coverage=dict(insertSeconds=count/fps, insertFraction=count/total,
                                budgetFraction=fraction, longGaps=gaps))
    if early:
        propose(project, words, inserted, early, track, faces)
    return sorted(inserted, key=lambda clip: clip["at"])
