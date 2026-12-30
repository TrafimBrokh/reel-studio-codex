"""Confirm only reproducible, static title geometry fixes after a fresh review."""

import review_rubric
import visual_qa
from tracks import bus


_FRAME = (0, 0, 1, 1)
_FIELDS = {"x", "y", "scale"}
_CODES = ("title_clipped", "title_unsafe")


def _matches(edit, info, duration):
    fps = edit["fps"]
    end = max(round((c["at"] + c["duration"]) * fps) for c in edit["clips"])
    return (info["width"] == edit["width"] and info["height"] == edit["height"]
            and type(info["fps"]) in (int, float) and abs(info["fps"] - fps) <= .05
            and type(duration) in (int, float) and round(duration * fps) == end)


def _covered(before, after, report, previous):
    qa, director = report["quality"], report["director"]
    complete, _ = review_rubric._technical(qa, director)
    return (complete and qa.get("project") is True and not qa.get("warnings") and not report.get("warnings")
            and director.get("projectMatchesDuration") is True
            and type(director["audio"]) is bool and type(director["duration"]) in (int, float)
            and abs(director["duration"] - qa["duration"]) <= .00001
            and all(before[k] == after[k] for k in ("width", "height", "fps"))
            and _matches(after, qa, qa["duration"])
            and qa.get("sampleFps", qa["fps"]) == after["fps"]
            and qa["samples"] == round(qa["duration"] * after["fps"])
            and ("export" not in previous or _matches(before, previous["export"], previous["duration"])))


def _visible(layers, title):
    if (title["kind"] != "text" or title["opacity"] != 1 or title["keyframes"]
            or title["fadeIn"] or title["fadeOut"] or title["effect"] != "none"
            or title["mask"] != "none" or title.get("maskPath")):
        return False
    # The compositor draws higher tracks last, preserving list order on ties.
    # Any active upper picture could obscure the title for part of the interval.
    for other in reversed(layers):
        if other is title:
            return True
        if (other["kind"] != "audio" and (other["opacity"] or other["keyframes"])
                and other["at"] < title["at"] + title["duration"] - 1e-9
                and title["at"] < other["at"] + other["duration"] - 1e-9):
            return False
    return False


def _changed(old, new, edits, key):
    delta = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
    if not delta or not delta <= _FIELDS:
        return False
    approved = [item for item in edits if item["clip"] == old["id"] and item["fix"] == key]
    return (len(approved) == len(delta) and {e["op"] for e in approved} == delta
            and all(type(e["value"]) in (int, float) and e["value"] == new[e["op"]]
                    for e in approved))


def _anchor(code, ident):
    # Use the same clip identity as review_rubric._findings, without guessing from timestamps.
    return review_rubric._fix("quality", code, (None, None), "high", "Title", "Check bounds",
                              anchor=[ident])["id"]


def _reported(issues, ident, findings):
    for issue in issues:
        if issue["code"].startswith("title_"):
            other = issue.get("evidence", {}).get("otherClipId")
            if not issue.get("clipId") or ident in (issue["clipId"], other):
                return True
            if issue["code"] == "title_clipped" and _anchor(issue["code"], issue["clipId"]) not in findings:
                return True
    return False


def _evidence(old, new, finding, width, height):
    span = (round(old["at"], 6), round(old["at"] + old["duration"], 6))
    code = finding["code"]
    if (finding["id"] != _anchor(code, old["id"]) or finding["source"] != "quality"
            or any(type(finding[k]) not in (int, float) or finding[k] != expected
                   for k, expected in zip(("start", "end"), span))):
        return None
    a = visual_qa.title_bounds(old, width, height)
    b = visual_qa.title_bounds(new, width, height)
    clipped = visual_qa._outside(a, _FRAME)
    if (clipped != (code == "title_clipped") or not visual_qa._outside(a, visual_qa.SAFE)
            or visual_qa._outside(b, visual_qa.SAFE)
            or (b[2] - b[0]) * width < 1 or (b[3] - b[1]) * height < 1):
        return None
    return dict(code=code, before=list(a), after=list(b), safe=list(visual_qa.SAFE))


def measure(before, after, plan, report, previous):
    """Map confirmed issue IDs to normalized boxes. Leave every uncertain ID open.

    The caller authenticates the preview and provides both validated projects.
    This checks geometry only. It cannot establish contrast or readability.
    """
    try:
        if not _covered(before, after, report, previous):
            return {}
        layers = [sorted(bus(edit)["clips"], key=lambda c: c["track"]) for edit in (before, after)]
        prior, current = [{c["id"]: c for c in rows} for rows in layers]
        findings = {f["id"]: f for f in previous["fixes"]}
        if len(findings) != len(previous["fixes"]):
            return {}
        verified = {}
        for edit in plan["edits"]:
            key, ident = edit["fix"], edit["clip"]
            finding = findings.get(key)
            if not finding or finding["code"] not in _CODES or key in verified:
                continue
            old, new = prior.get(ident), current.get(ident)
            if (not old or not new or not _visible(layers[0], old) or not _visible(layers[1], new)
                    or not _changed(old, new, plan["edits"], key)
                    or _reported(report["quality"]["issues"], ident, findings)):
                continue
            proof = _evidence(old, new, finding, before["width"], before["height"])
            if proof:
                verified[key] = proof
        return verified
    except (KeyError, TypeError, AttributeError, ValueError, OSError, ArithmeticError):
        # Incomplete diagnostics or unavailable glyph metrics cannot prove a fix.
        return {}
