"""Verify a complete timeline gap closed by restoring one static picture layer."""
import brief_report
import project
import visual_qa
import review_rubric
from tracks import bus
from verify_recut_bounds import _covered


def _layout(project):
    fps = project["fps"]
    clips = sorted(bus(project)["clips"], key=lambda c: (c["at"], c["track"]))
    end = max(round((c["at"] + c["duration"]) * fps) for c in clips)
    visible = [c for c in clips if c["kind"] != "audio" and max(brief_report._channels(c, "opacity")) > 0]
    gaps = {(round(g["at"], 6), round(g["at"] + g["duration"], 6))
            for g in brief_report._gaps(visible, end, fps)}
    return end, gaps, {c["id"]: c for c in clips}


def _restored(old, new, start, end):
    return (old["kind"] in ("image", "video") and old["opacity"] == 0
            and new == dict(old, opacity=1) and not old["keyframes"]
            and not old["fadeIn"] and not old["fadeOut"] and not old.get("maskPath")
            and old["mask"] == old["effect"] == "none" and old["fit"] == "cover"
            and old["x"] == old["y"] == .5 and old["rotation"] == 0 and old["scale"] == 1
            and round(old["at"], 6) <= start < end <= round(old["at"] + old["duration"], 6)
            and project.media_info(old["path"]).get("alpha") is False)


def _check_pixels(movie, fps, proofs):
    # An opaque layer can still show exactly the same blank canvas. Even a
    # single-frame gap needs visible contrast in the decoded replacement.
    pending = {}
    for key, row in proofs.items():
        span = range(round(row["start"] * fps), round(row["end"] * fps))
        pending.update(dict.fromkeys(span, key))
        row.update(frames=0, minLumaRange=255)
    if not pending:
        return {}
    for index, frame in enumerate(visual_qa._frames(movie, fps, (48, 48))):
        key = pending.pop(index, None)
        if key:
            low, high = frame.getextrema()
            row = proofs[key]
            row["frames"] += 1
            row["minLumaRange"] = min(row["minLumaRange"], high - low)
    if pending:
        return {}
    return {k: v for k, v in proofs.items() if v["frames"] and v["minLumaRange"] >= 12}


def measure(before, after, plan, report, previous, *, movie=None):
    """Use normalized timelines and an authenticated plan. This proves layer coverage only."""
    try:
        if (not _covered(before, after, report, previous)
                or before.get("trackSettings") != after.get("trackSettings")
                or any(i["code"] in ("visual_gap", "black", "freeze", "dark", "flat") for i in report["quality"]["issues"])):
            return {}
        stop, gaps, prior = _layout(before)
        new_stop, remaining, current = _layout(after)
        findings = {f["id"]: f for f in previous["fixes"]}
        if stop != new_stop or remaining or len(findings) != len(previous["fixes"]):
            return {}
        verified = {}
        for item in plan["edits"]:
            key, ident = item["fix"], item["clip"]
            issue = findings.get(key)
            if (not issue or issue["source"] != "quality" or issue["code"] != "visual_gap"
                    or item["op"] != "opacity" or type(item["value"]) not in (int, float)
                    or item["value"] != 1):
                continue
            start, end = issue["start"], issue["end"]
            if (type(start) not in (int, float) or type(end) not in (int, float)
                    or (start, end) not in gaps or end > report["quality"]["duration"]):
                continue
            expected = review_rubric._fix("quality", "visual_gap", (start, end), "medium",
                                          "Gap", "Check picture")
            if key == expected["id"] and _restored(prior[ident], current[ident], start, end):
                verified[key] = dict(code="visual_gap", before=0, after=1, start=start, end=end)
        return _check_pixels(movie, after["fps"], verified) if movie else verified
    except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError):
        return {}
