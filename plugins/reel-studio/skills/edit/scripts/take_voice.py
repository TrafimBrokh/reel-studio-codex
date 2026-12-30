"""Bounded, within-line retake preferences from audible delivery cues."""
import math
from statistics import median
import subprocess

from take_voice_audio import decode
from take_voice_pitch import pitch

DELIVERIES = ("off", "auto", "calm", "energetic", "expressive")
RATE = 8000
FRAME = 400
HOP = 200


def _unit(x):
    return max(0., min(1., x))


def _spread(values):
    ordered = sorted(values)
    end = len(ordered) - 1
    return ordered[round(.9 * end)] - ordered[round(.1 * end)]


def _measure(row, fps):
    """Inspect the spoken interval only. Keep no waveform or speaker identifier."""
    start = row["cues"][0][0] / fps
    end = row["cues"][-1][1] / fps
    length = (row["cues"][-1][1] - row["cues"][0][0]) / fps
    report = dict(fit=None, adjustment=0., confidence=0., reason="", start=start, end=end)
    if not .6 <= length <= 30 or len(row["words"]) < 2:
        report["reason"] = "Use 0.6–30 seconds and at least two spoken words."
        return report
    try:
        pcm = decode(row["path"], start, end)
    except (OSError, ValueError, subprocess.SubprocessError):
        report["reason"] = "Could not sample this take."
        return report
    if len(pcm) < (length - .05) * RATE:
        report["reason"] = "Audio ends before the line."
        return report
    if row["metrics"].get("clipFraction", 0) > .01 or sum(abs(x) >= 32500 for x in pcm) > .01 * len(pcm):
        report["reason"] = "Signal clipping makes delivery unreliable."
        return report

    offsets = range(0, len(pcm) - FRAME + 1, HOP)
    levels = [10 * math.log10(max(1, sum(x*x for x in pcm[i:i+FRAME]) / FRAME) / 32768**2)
              for i in offsets]
    gate = max(-51., sorted(levels)[int(.8 * len(levels))] - 18)
    active, contour, strengths = [], [], []
    quiet = paused = 0
    for i, level in zip(offsets, levels):
        if level < gate:
            quiet += 1
            contour.append(None)
            continue
        if quiet >= 4:
            paused += quiet
        quiet = 0
        active.append(level)
        hz, periodicity = pitch(pcm[i:i+FRAME], RATE)
        if hz and periodicity >= .60:
            contour.append(12 * math.log2(hz))
            strengths.append(periodicity)
        else:
            contour.append(None)
    paused += quiet if quiet >= 4 else 0
    voiced = [s for s in contour if s is not None]
    report.update(wordsPerSecond=round(len(row["words"]) / length, 2),
                  pauseFraction=round(paused / len(levels), 3),
                  voicedFraction=round(len(voiced) / len(levels), 3))
    if len(voiced) < 10 or report["voicedFraction"] < .18:
        report["reason"] = "Too little periodic speech for a pitch contour."
        return report

    # Avoid treating isolated octave errors as deliberate emphasis. Never bridge silence.
    smooth = contour[:]
    for i in range(1, len(contour) - 1):
        window = contour[i-1:i+2]
        if None not in window:
            smooth[i] = median(window)
    steps = [abs(a-b) for a, b in zip(smooth, smooth[1:]) if a is not None and b is not None]
    span = _spread([s for s in smooth if s is not None])
    variation = _spread(active)
    regularity = median(strengths)
    report.update(pitchHz=round(2**(median(voiced)/12), 1), pitchRangeSt=round(span, 2),
                  energyRangeDb=round(variation, 2), periodicity=round(regularity, 3))
    if len(steps) < 7 or sum(v > 6 for v in steps) > .15 * len(steps) or span > 18:
        report["reason"] = "Pitch tracking is fragmented or unstable."
        return report
    centre = median(active)
    if span < .2 and median(abs(level-centre) for level in active) < .4:
        report["reason"] = "Steady tone without usable speech dynamics."
        return report
    # This is a signal sufficiency indicator, not a calibrated probability.
    evidence = (_unit(len(voiced) / 18) * _unit(report["voicedFraction"] / .33)
                * _unit((regularity - .48) / .35))
    report["confidence"] = round(evidence, 3)
    if evidence < .60:
        report["reason"] = "Limited voiced coverage or weak periodicity."
    return report


def _fit(m, target):
    # Use relative pitch excursions and within-take energy spread, never mean pitch or gain.
    melody = _unit(m["pitchRangeSt"] / 9)
    dynamics = _unit(m["energyRangeDb"] / 15)
    pace = _unit((m["wordsPerSecond"] - 1) / 3)
    rest = _unit(m["pauseFraction"] / .35)
    if target == "calm":
        return .46*(1-melody) + .17*(1-dynamics) + .27*(1-pace) + .10*rest
    if target == "energetic":
        return .32*melody + .24*dynamics + .32*pace + .12*(1-rest)
    if target == "expressive":
        return .65*melody + .28*dynamics + .07*rest
    # Auto prefers moderate contrast and a conversational pace.
    return 1 - (.46*abs(melody-.55) + .24*abs(dynamics-.65)
                + .20*abs(pace-.5) + .10*abs(rest-.25))


def rank(group, delivery, fps):
    """Write comparable evidence to every alternative. A missing sample disables the group."""
    if delivery == "off":
        return dict(target=delivery, status="off", reason="Delivery scoring disabled.", changed=False)
    if delivery not in DELIVERIES or not group:
        raise ValueError("Expected a supported delivery preference and a group of takes.")
    summary = dict(target=delivery, status="single", reason="No alternative to compare.", changed=False)
    if len(group) == 1:
        group[0]["metrics"]["delivery"] = dict(confidence=0., fit=None, adjustment=0., reason=summary["reason"])
        return summary
    rows = [_measure(line, fps) for line in group]
    for line, evidence in zip(group, rows):
        line["metrics"]["delivery"] = evidence
    if any(row["reason"] for row in rows):
        reason = "Insufficient evidence for at least one alternative."
    else:
        fits = [round(_fit(row, delivery), 3) for row in rows]
        for row, fit in zip(rows, fits):
            row["fit"] = fit
        minimum = min(fits)
        if round(max(fits) - minimum, 3) >= .05:
            confidence = min(row["confidence"] for row in rows)
            for row in rows:
                row["adjustment"] = round(8 * confidence * (row["fit"] - minimum), 3)
                row["reason"] = "Relative fit to the requested delivery."
            summary.update(status="ranked", reason="Comparable voiced passages with distinct delivery cues.")
            return summary
        reason = "Delivery estimates too close to distinguish."
    for row in rows:
        row["reason"] = row["reason"] or reason
    summary.update(status="uncertain", reason=reason)
    return summary
