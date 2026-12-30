"""Check face visibility and pacing in the first eight seconds of a talking-head export."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from opening_review import _sample, _timing
from reel import local
from talking_vision import detect_faces

STYLES = ("rapid", "intimate")


def _face(row):
    """Keep only observation labels. Neither detector diagnostics nor boxes leave the run."""
    if not isinstance(row, dict) or "error" in row or not isinstance(row.get("faces"), list):
        return "unknown", "detector_unavailable"
    faces = row["faces"]
    if not faces:
        return "missing", "no_detection"
    if len(faces) > 1:
        return "unknown", "multiple_faces"
    face = faces[0]
    if not isinstance(face, dict):
        return "unknown", "invalid_box"
    values = [face.get(k) for k in ("x", "y", "w", "h", "confidence")]
    if not all(type(v) in (float, int) and 0 <= v <= 1 for v in values):
        return "unknown", "invalid_box"
    x, y, w, h, confidence = values
    if min(w, h) <= 0 or max(x + w, y + h) > 1 + 1e-9:
        return "unknown", "invalid_box"
    if confidence < .5:
        return "unknown", "low_confidence"
    if w * h < .02 - 1e-9:
        return "visible", "small_face"
    if min(x, y, 1 - x - w, 1 - y - h) < .02 - 1e-9:
        return "visible", "near_edge"
    return "visible", None


def _visibility(samples, style, incomplete):
    opening = [s for s in samples if s["time_s"] < 3]
    visible = [s for s in samples if s["face"] == "visible"]
    early = [s for s in opening if s["face"] == "visible"]
    unknown = sum(s["face"] == "unknown" for s in samples)
    reasons = []
    if samples[0]["face"] == "missing":
        reasons.append("no_face_on_first_sample")
    if len(early) < .75 * len(opening):
        reasons.append("low_opening_coverage")
    if any(s["issue"] for s in early):
        reasons.append("check_opening_framing")
    if style == "intimate" and len(visible) < .8 * len(samples):
        reasons.append("low_intimate_coverage")
    status = "review" if reasons else "ok"
    if incomplete or unknown:
        status = "unknown"
        reasons = []
        if incomplete:
            reasons.append("incomplete_opening")
        if unknown:
            reasons.append("check_uncertain_samples")
    return dict(status=status, visible_samples=len(visible), unknown_samples=unknown,
                missing_samples=len(samples) - len(visible) - unknown,
                first_visible_s=visible[0]["time_s"] if visible else None,
                opening_samples=len(opening), opening_visible_samples=len(early), reasons=reasons)


def _pace(samples, end, style, incomplete):
    start = samples[0]["time_s"]
    cuts = [s["time_s"] for s in samples[1:] if s["cut_candidate"]]
    bounds = [start, *cuts, end]
    longest = max(b - a for a, b in zip(bounds, bounds[1:]))
    # A flash can register as two opposite changes one tick apart.
    if incomplete:
        status, reason = "unknown", "incomplete_opening"
    elif any(b - a <= .25 for a, b in zip(cuts, cuts[1:])):
        status, reason = "unknown", "adjacent_changes"
    elif style == "rapid" and longest > 2:
        status, reason = "review", "long_hold"
    elif style == "intimate" and 2 * len(cuts) > end - start:
        status, reason = "review", "frequent_changes"
    else:
        status, reason = "ok", None
    return dict(status=status, cut_candidates_s=cuts, longest_hold_s=round(longest, 6),
                reason=reason)


def assess(frames, detections, seconds, style):
    """Assess one ordered 4 Hz opening grid. Use the actual end for the final partial hold."""
    if style not in STYLES:
        raise ValueError("Choose rapid or intimate")
    if not 1 <= len(frames) <= 32 or len(frames) != len(detections):
        raise ValueError("Expected 1 to 32 samples and one detection result per frame")
    if type(seconds) not in (int, float) or not 0 < seconds <= 8:
        raise ValueError("Expected an opening of up to eight seconds")
    samples = []
    for frame, row in zip(frames, detections):
        if not isinstance(frame, dict):
            raise ValueError("Expected a sample with a timestamp and cut flag")
        time = frame.get("time_s")
        cut = frame.get("cut_candidate")
        if (type(time) not in (int, float) or not 0 <= time < seconds or time % .25
                or (samples and time != samples[-1]["time_s"] + .25) or type(cut) is not bool):
            raise ValueError("Expected consecutive quarter-second samples with cut flags")
        face, issue = _face(row)
        samples.append(dict(time_s=time, cut_candidate=cut, face=face, issue=issue))
    end = min(seconds, samples[-1]["time_s"] + .25)
    incomplete = samples[0]["time_s"] > 0 or end < seconds or end < 1
    visibility = _visibility(samples, style, incomplete)
    pace = _pace(samples, end, style, incomplete)
    statuses = (visibility["status"], pace["status"])
    status = "unknown" if "unknown" in statuses else "review" if "review" in statuses else "ok"
    notes = [
        "Face detections cannot identify the speaker or verify speech, gaze or unobstructed text.",
        "Motion or flashes can resemble cuts. Similar shots and events between samples can be missed.",
        "Style thresholds are review prompts. Check the original video before changing an edit.",
    ]
    if incomplete:
        notes.append("The sampled picture starts late, ends early or covers less than one second.")
    if any(s["issue"] == "detector_unavailable" for s in samples):
        notes.append("Some frames could not be analyzed. Check macOS Vision and the Swift command line tools.")
    return dict(schema="reel-studio.talking-check.v1", style=style, status=status,
                opening_s=seconds, fps=4, visibility=visibility, pace=pace, samples=samples, notes=notes)


def analyze(video, style):
    """Use the opening review's bounded picture sampler without exporting a sheet or analyzing audio."""
    if style not in STYLES:
        raise ValueError("Choose rapid or intimate")
    source = local(video)
    if source.suffix.lower() not in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
        raise ValueError("Choose a local MP4, MOV, M4V, WebM or MKV file")
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        try:
            duration, delay, _ = _timing(source)
            frames, _, _ = _sample(source, folder, duration, delay, 0)
        except subprocess.TimeoutExpired:
            raise ValueError("Opening review timed out") from None
        last = frames[-1]["time_s"]
        end = min(8., duration if last < duration else last + .25)
        try:
            rows = detect_faces([folder / frame["file"] for frame in frames])
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            rows = None
        if not isinstance(rows, list) or len(rows) != len(frames):
            # A partial batch cannot safely be aligned to individual timestamps.
            rows = [None] * len(frames)
        return assess(frames, rows, end, style)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--style", required=True, choices=STYLES)
    parser.add_argument("--out", "-o", required=True, type=Path, help="New private JSON file")
    args = parser.parse_args()
    try:
        out = args.out.expanduser()
        if out.exists() or out.is_symlink():
            raise FileExistsError("Choose a new report file")
        report = analyze(args.video, args.style)
        payload = json.dumps(report, allow_nan=False, indent=2) + "\n"
        out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                       "w", encoding="utf-8") as file:
            file.write(payload)
        print(report["status"])
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
