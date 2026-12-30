"""Choose opening edits from the mapped dialogue and the existing picture."""
import math

import adaptive_open_motion
import adaptive_open_speech
import adaptive_open_zoom
from talking_head_words import _terms


def choose(project, words, rows, used, identity, track, rapid, intimate, total, occupied, remaining):
    """Return an audit plus at most two distinct early visual matches."""
    fps = project["fps"]
    seconds = min(5, total/fps)
    speech = adaptive_open_speech.analyze(words, seconds)
    activity = adaptive_open_motion.measure(project, track)
    measured = activity["status"] == "measured"
    end = min(5*fps, total-fps)
    if occupied:
        # Match the regular one-second speaker gap before authored picture.
        end = min(end, occupied[0][0]-fps)
    minimum = math.ceil(.5*fps)
    sources, hits = {}, []
    for start, hit, shot, evidence in rows:
        if (evidence != "visual" or not 3*fps <= start <= end-minimum or
                (shot["end"]-shot["start"])*fps+1e-8 < minimum):
            continue
        path = shot["path"]
        if path not in sources:
            sources[path] = identity(path)
        if sources[path] not in used:
            hits.append((start, shot["id"], sources[path], hit["score"], _terms(hit["keyword"])))
    report = dict(seconds=seconds, speech=speech, activity=activity,
                  candidates=len({h[2] for h in hits}), zoomApplied=False)
    pair = []
    if intimate:
        mode, reason = "calm", "intimate"
    elif rapid:
        mode, reason = "fast", "explicit rapid opening"
    elif speech["pace"] < 1.6 or speech["longestPause"] >= 1.2:
        mode, reason = "calm", "sparse speech or sustained pause"
    elif any(a < 5*fps for a, _ in occupied):
        mode, reason = "calm", "existing opening overlay"
    elif activity["cuts"] >= 2 or (measured and activity["motion"] >= .06):
        mode, reason = "calm", "picture already active"
    else:
        mode, reason = "steady", "normal word timing"
        if speech["pace"] >= 2.7 and report["candidates"] >= 2 and remaining >= 2*minimum:
            # Use the strongest early cue followed by a *different* file.
            # Compare frames to keep half-second spacing exact at odd frame rates.
            hits.sort(key=lambda h: (-h[3], h[0], h[1]))
            for left in hits:
                right = next((r for r in hits if r[0]-left[0] >= minimum
                              and r[2] != left[2] and r[4] != left[4]), None)
                if right:
                    pair = [(item[0], item[1], "visual") for item in (left, right)]
                    mode, reason = "fast", "brisk speech with two visual matches"
                    break
    report.update(mode=mode, reasons=[reason])
    return report, pair


def propose(project, words, inserts, report, track, faces):
    """Prefer existing visual beats. Only a still, uncovered shot can take a push."""
    report["inserts"] = sum(clip["at"] < 5 for clip in inserts)
    speech, activity = report["speech"], report["activity"]
    if (report["mode"] != "steady" or report["inserts"] or speech["pace"] < 2 or
            activity["status"] != "measured" or activity["motion"] > .015 or activity["cuts"]):
        return
    if not faces:
        report["framing"] = "disabled"
        return
    import adaptive_open_framing
    # Aim for an accent in the speech. A nearby spoken word is a fallback.
    accents = speech["accents"]
    anchors = [w["start"] for w in words if 3 <= w["start"] <= 4.25
               and w["end"] > w["start"] and any(c.isalnum() for c in w["text"])]
    limit = min(5, max(c["at"]+c["duration"] for c in project["clips"])-1)
    for at in sorted(anchors, key=lambda t: (t not in accents, abs(t-3.5), t)):
        proposal = adaptive_open_zoom.suggest(project, at=at, duration=min(1, limit-at), track=track)
        if proposal:
            report["framing"] = adaptive_open_framing.check(project, proposal)
            if report["framing"] == "clear":
                report.update(mode="punch", zoom=proposal, reasons=["still picture with safe face margins"])
            return


def apply_opening(project, report):
    """Commit a checked proposal to the raw project after inserting cutaways."""
    opening = report.get("opening", {})
    if (opening.get("mode") != "punch" or opening.get("framing") != "clear"
            or opening.get("zoomApplied")):
        return False
    applied = adaptive_open_zoom.apply(project, opening.get("zoom"))
    opening["zoomApplied"] = applied
    if not applied:
        opening["reasons"].append("skipped stale or conflicting zoom")
    return applied
