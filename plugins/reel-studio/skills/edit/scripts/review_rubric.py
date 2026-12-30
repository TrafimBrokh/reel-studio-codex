"""Combine an original export's review and optional human checks without any I/O.

Model notes, audience changes and editing cues are hypotheses for playback.
Only technical errors and explicit human blockers require another cut.
"""
import hashlib
import json
import re


CHECKS = ("opening", "story", "pace", "legibility", "audio", "ending")
_PRIORITIES = ("high", "medium", "low")
_SOURCES = ("quality", "manual", "faces", "director", "retention", "gemini", "vision")
_PROJECT_END = 2 * 86400  # Project start and length can each be up to one day.
_CUES = {
    "slow_open": "The opening has little motion or sound.",
    "audio_open": "The opening relies on sound over a still image.",
    "quiet_hold": "The picture and soundtrack both hold.",
    "sound_only": "The picture holds while the soundtrack continues.",
    "fast_cuts": "Several cuts occur in quick succession.",
    "attention_dip": "The edit has fewer visual or audio cues after an accent.",
    "edge_focus": "High-contrast detail sits near the frame edge.",
    "reading_speed": "A title may be too brief to read.",
    "flat_arc": "The pace changes very little across the film.",
    "compare_opening": "A later shot has more movement or sound than the opening.",
}
_ACTIONS = {
    "opening": "Try starting on the clearest action and replay the first sentence.",
    "story": "Match each claim to the shot that demonstrates it, then check the sequence.",
    "pace": "Compare the passage with a shorter pause and check the transition aloud.",
    "legibility": "Check every caption at phone size and extend or shorten dense titles.",
    "audio": "Replay the speech and check word endings, level changes and sync.",
    "ending": "Keep the promised outcome in frame through the last word.",
    "duration_mismatch": "Match the full export to its project before changing any clips.",
    "visual_gap": "Check the adjacent cuts and close any unintended gap.",
    "black": "Step through both edges of the dark section. Restore any missing frames.",
    "dark": "Check the subject on a phone. Lift shadows if essential detail disappears.",
    "highlights": "Compare the bright area with the source and recover detail before export.",
    "flat": "Confirm the solid background is intentional and the intended layers are visible.",
    "blur": "Compare the original focus with the export and check the extent of any privacy masks.",
    "freeze": "Check both sides of the hold. Trim repeated frames if the pause is unintentional.",
    "flash": "Step through the cut and remove stray frames or soften a sudden exposure change.",
    "vision_readability": "Replay the title on a phone and check its contrast and hold time.",
    "vision_crop": "Check both edges of the shot before adjusting the crop.",
    "vision_overlap": "Review the full overlap and move the layer that obscures the subject.",
    "vision_exposure": "Compare the subject with the source before changing exposure.",
    "vision_composition": "Replay from the previous shot and verify where the eye lands.",
    "vision_continuity": "Check the action on both sides of the cut and align the movement.",
    "title_clipped": "Move the title inside the frame and verify the whole animation.",
    "title_unsafe": "Allow space for the player controls and check the title on a phone.",
    "title_collision": "Separate the titles in time or position and replay the overlap.",
    "face_title": "Move the caption away from the face and check its full duration.",
    "face_edge": "Reframe the subject and check both ends of the shot.",
}


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a review object")
    return value


def _rows(data, field, limit):
    rows = data.get(field)
    if not isinstance(rows, list) or len(rows) > limit or any(not isinstance(r, dict) for r in rows):
        raise ValueError(f"Expected up to {limit} entries in {field}")
    return rows


def _text(value, limit=600):
    if not isinstance(value, str) or not 1 <= len(value) <= limit or not value.isprintable() or not value.strip():
        raise ValueError(f"Use printable review text of 1–{limit} characters")
    return value.strip()


def _slug(value, pattern=r"[a-z][a-z0-9_-]{0,47}"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("Invalid review ID or code")
    return value


def _span(row, duration, *, nullable=False, tolerance=0):
    if "start" not in row or "end" not in row:
        raise ValueError("Include both start and end")
    a, b = row["start"], row["end"]
    if nullable and a is None and b is None:
        return None, None
    if type(a) not in (int, float) or type(b) not in (int, float) or not 0 <= a < b <= _PROJECT_END:
        raise ValueError("Use a positive time range in seconds")
    if b > duration:
        if b > duration + tolerance:
            raise ValueError("Time range falls outside the export")
        # A mismatched project can include clips entirely after the rendered section.
        return (a, duration) if a < duration else (None, None)
    return a, b


def _fix(source, code, span, priority, issue, action, *, blocking=False, anchor=None, key=None):
    if priority not in _PRIORITIES:
        raise ValueError("Choose high, medium or low priority")
    code = _slug(code)
    if key is None:
        # Keep clip and script anchors across trims. Never expose raw project identifiers.
        if anchor is None:
            anchor = [round(float(t), 6) if t is not None else None for t in span]
        raw = json.dumps([code, anchor], ensure_ascii=True).encode()
        key = source + "-" + hashlib.sha256(raw).hexdigest()[:16]
    return dict(id=key, source=source, code=code, start=span[0], end=span[1], priority=priority,
                issue=_text(issue), action=_text(action), blocking=blocking)


def _manual(data, duration, audio, fixes):
    if "checks" not in data or set(data) - {"checks", "notes", "rules"}:
        raise ValueError("Supply checks and optionally notes and rules")
    checks = dict.fromkeys(CHECKS, "unknown")
    for name, result in _object(data["checks"]).items():
        silent = name == "audio" and audio is False and result == "na"
        if name not in checks or (result not in ("pass", "fail", "unknown") and not silent):
            raise ValueError("Invalid manual check. Only silent exports allow audio na")
        checks[name] = result

    seen, detailed = set(), set()
    notes = _rows(data, "notes", 100) if "notes" in data else ()
    for note in notes:
        if set(note) != {"id", "category", "priority", "start", "end", "issue", "action"}:
            raise ValueError("Use the manual note fields only")
        key, name = _slug(note["id"]), note["category"]
        if key in seen or name not in CHECKS:
            raise ValueError("Use a unique manual note ID and a known check category")
        seen.add(key)
        high = note["priority"] == "high"
        if high:
            detailed.add(name)
        fixes.append(_fix("manual", name, _span(note, duration, nullable=True), note["priority"],
                          note["issue"], note["action"], blocking=high, key="manual-note-" + key))
    for name, status in checks.items():
        if status == "fail" and name not in detailed:
            fixes.append(_fix("manual", name, (None, None), "high", f"Failed {name} check.",
                              _ACTIONS[name], blocking=True, key="manual-check-" + name))

    rules = _object(data.get("rules", {}))
    if len(rules) > 64:
        raise ValueError("Use up to 64 review rules")
    for key, status in rules.items():
        _slug(key, r"[a-z][a-z0-9-]{0,39}")
        if status not in ("pass", "fail", "unknown"):
            raise ValueError("Invalid manual rule status")
        if status == "fail":
            fixes.append(_fix("manual", "rule", (None, None), "high", f"Failed review rule {key}.",
                              f"Revisit the approved rule {key} and verify the new export.",
                              blocking=True, key="manual-rule-" + key))
    return checks, dict(rules)


def _findings(source, data, duration, mismatch):
    for row in _rows(data, "issues", 256):
        code = _slug(row.get("code"))
        severity = row.get("severity")
        if severity not in ("error", "warning", "info"):
            raise ValueError("Invalid issue severity")
        priority = {"error": "high", "warning": "medium", "info": "low"}[severity]
        blocker = source == "quality" and severity == "error"
        project = source == "quality" and (code.startswith("title_") or code == "visual_gap")
        # Face and frame detectors round their timestamps at different precision.
        tolerance = (_PROJECT_END if mismatch else .25) if project else .00001
        span = _span(row, duration, tolerance=tolerance)
        anchor = None
        if "clipId" in row:
            # Preserve exact IDs (including spaces) inside the digest only.
            anchor = [row["clipId"]]
            if code == "title_collision":
                other = _object(row.get("evidence", {})).get("otherClipId")
                if other is not None:
                    anchor.append(other)
            if any(not isinstance(k, str) or not k.strip() or len(k) > 128 or "\0" in k for k in anchor):
                raise ValueError("Invalid project clip identifier")
        action = _ACTIONS.get(code, "Replay this interval at normal speed and check the reported frame.")
        yield _fix(source, code, span, priority, row.get("message"), action,
                   blocking=blocker, anchor=anchor)


def _gemini(data, duration):
    # A remuxed MP4 with AAC padding can report a slightly longer duration.
    padding = max(0, data.get("duration", duration) - duration)
    for row in _rows(data, "notes", 10):
        yield _fix("gemini", row.get("category", "review"), _span(row, duration, tolerance=padding),
                   row.get("priority", "medium"), row.get("issue"), row.get("suggestion"))
    coverage = _rows(data, "coverage", 40) if "coverage" in data else ()
    for number, row in enumerate(coverage, 1):
        if type(row.get("line")) is not int or row["line"] != number:
            raise ValueError("Use script coverage in line order")
        span = _span(row, duration, nullable=True, tolerance=padding)
        conflict = row.get("audio") in ("missing", "changed") or row.get("evidence") == "contradicts"
        if (conflict or row.get("audio") in ("no_track", "unclear") or row.get("evidence") == "missing"
                or row.get("graphicTiming") in ("early", "late", "too_short")
                or row.get("cognitiveLoad") == "overloaded"):
            issue = f"Line {number} · " + _text(row.get("discrepancy"), 200)
            yield _fix("gemini", "script_line", span, "high" if conflict else "medium",
                       issue, row.get("suggestion"), anchor=number)


def _order(fixes, duration):
    def rank(row):
        return (not row["blocking"], _PRIORITIES.index(row["priority"]), _SOURCES.index(row["source"]),
                row["code"] != "duration_mismatch",
                row["start"] if row["start"] is not None else duration, row["end"] or duration,
                row["id"], row["issue"], row["action"])

    fixes.sort(key=rank)
    # Repeated detections on one clip still need individually addressable IDs.
    counts = {}
    for fix in fixes:
        key = fix["id"]
        counts[key] = counts.get(key, 0) + 1
        if counts[key] > 1:
            fix["id"] = f"{key}-{counts[key]}"


def _technical(quality, director):
    """Partial historical summaries can yield advice but cannot prove coverage."""
    summary = _object(quality.get("summary", {}))
    samples = quality.get("samples", 0)
    if type(samples) is not int or samples < 0 or type(summary.get("truncated", False)) is not bool:
        raise ValueError("Invalid technical coverage")
    aligned = director.get("projectMatchesDuration")
    if aligned is not None and type(aligned) is not bool:
        raise ValueError("Invalid project alignment")
    issues = _rows(quality, "issues", 256)
    mismatch = aligned is False or any(row.get("code") == "duration_mismatch" for row in issues)
    status = "review" if issues else "clear"
    complete = (samples > 0 and summary.get("truncated") is False and "duration" in director
                and director.get("audio") is not None and quality.get("status", status) == status)
    counts = dict(total=len(issues))
    for field, level in (("errors", "error"), ("warnings", "warning"), ("info", "info")):
        counts[field] = sum(i.get("severity") == level for i in issues)
    for field, expected in counts.items():
        if field in summary and (type(summary[field]) is not int or summary[field] != expected):
            complete = False
    return complete and not mismatch, mismatch


def synthesize(report, manual=None):
    """Return a versioned verdict from film_review.review, never its repair copy."""
    quality = _object(_object(report).get("quality"))
    director = _object(report.get("director"))
    duration = quality.get("duration")
    if type(duration) not in (int, float) or not 0 < duration <= 1800:
        raise ValueError("Expected a positive export duration of up to 30 minutes")
    audio = director.get("audio")
    if audio is not None and type(audio) is not bool:
        raise ValueError("Expected a boolean audio flag")
    sources = [k for k in _SOURCES if k != "manual" and report.get(k) is not None]
    fixes, warnings = [], []
    for source in [None] + sources:
        data = _object(report[source]) if source else report
        notices = data.get("warnings", [])
        if not isinstance(notices, list) or len(notices) > 32:
            raise ValueError("Invalid review warnings")
        warnings.extend(_text(n) for n in notices)
        if "duration" in data:
            length = data["duration"]
            tolerance = .1 if source == "gemini" else .00001
            if (type(length) not in (int, float) or not 0 < length <= 1800
                    or abs(length - duration) > tolerance):
                raise ValueError("Check that all review sections refer to the same export")

    complete, mismatch = _technical(quality, director)
    if not complete:
        warnings.append("Verify frame coverage, report completeness and the matching export before sign-off.")
    if "faces" in sources and _object(report["faces"].get("summary", {})).get("truncated"):
        warnings.append("Face review listed only a subset of its findings. Check the full export.")
    for source in ("quality", "faces", "vision"):
        if source in sources:
            fixes.extend(_findings(source, report[source], duration, mismatch))

    for row in _rows(director, "recommendations", 24):
        level = row.get("priority")
        if type(level) is not int or not 1 <= level <= 4:
            raise ValueError("Invalid director priority")
        code = _slug(row.get("code"))
        fixes.append(_fix("director", code, _span(row, duration, tolerance=.00001),
                          ("low", "medium", "medium", "high")[level-1],
                          _CUES.get(code, "Editing cue to check in playback."), row.get("message")))
    if "retention" in sources:
        for row in _rows(report["retention"], "drops", 10):
            fixes.append(_fix("retention", "drop", _span(row, duration, tolerance=.00001),
                              "low", row.get("message"),
                              "Compare these two measurements with playback. Check the surrounding cut."))
    if "gemini" in sources:
        fixes.extend(_gemini(report["gemini"], duration))

    if manual is not None:
        sources.append("manual")
    checks, rules = _manual(_object(manual) if manual is not None else {"checks": {}}, duration, audio, fixes)
    complete = complete and "unknown" not in checks.values() and "unknown" not in rules.values()
    _order(fixes, duration)
    priority = fixes[0] if fixes else None
    verdict = "recut" if priority and priority["blocking"] else "ready" if complete else "incomplete"
    return dict(schemaVersion=1, verdict=verdict, duration=duration, priority=priority, fixes=fixes,
                warnings=list(dict.fromkeys(warnings)), sources=sources, checks=checks, rules=rules)
