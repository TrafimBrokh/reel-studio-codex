"""Estimate a repeating pulse from frame RMS levels, without decoding audio."""
import math
from statistics import median


def _attacks(levels, rate):
    """Find sharp rises above the previous 60 ms. Count each transient once."""
    floor = max(1e-5, .04 * max(levels, default=0))
    width = max(1, round(.06 * rate))
    gap = max(1, round(.12 * rate))
    previous = 0.0
    peaks = []
    for i, level in enumerate(levels):
        baseline = previous / min(i, width) if i else 0
        rise = level - baseline
        if rise > max(floor, baseline * .18):
            if not peaks or i - peaks[-1][0] >= gap:
                peaks.append((i, rise))
            elif rise > peaks[-1][1]:
                peaks[-1] = (i, rise)
        previous += level
        if i >= width:
            previous -= levels[i-width]
    return peaks


def rhythm(envelope, rate=50):
    """Estimate 60–185 BPM from normalized mono RMS frames sampled at rate Hz.

    Confidence measures repeatability, while pulse also accounts for attack
    contrast. Neither is a calibrated probability. Return no tempo for fewer
    than three attacks or insufficient agreement between intervals.
    """
    if type(rate) not in (int, float) or not 10 <= rate <= 1000:
        raise ValueError("Expected an RMS frame rate of 10 to 1000 Hz")
    if any(type(v) not in (int, float) or not 0 <= v <= 1 for v in envelope):
        raise ValueError("Expected normalized RMS levels between 0 and 1")
    empty = dict(tempoBpm=None, tempoConfidence=0.0, pulse=0.0)
    peaks = _attacks(envelope, rate)
    if len(peaks) < 3:
        return empty

    # Vote for distances between nearby attacks. A skipped onset counts less
    # than an adjacent pair, reducing half-tempo aliases on regular clicks.
    first = math.floor(60 * rate / 185)
    last = math.ceil(rate)
    votes = [0.0] * (last + 1)
    for i, (frame, _) in enumerate(peaks):
        for j in range(i+1, len(peaks)):
            distance = peaks[j][0] - frame
            if distance > last:
                break
            if distance >= first:
                votes[distance] += 1 / (j-i)
    if not any(votes):
        return empty

    # A beat between frames alternates between neighboring integer distances.
    # Average those distances before inversion to avoid a systematic BPM bias.
    tolerance = max(1, round(.03 * rate))

    def nearby(lag):
        return range(max(first, lag-tolerance), min(last, lag+tolerance)+1)

    winner = max(range(first, last+1), key=lambda k: sum(votes[d] for d in nearby(k)))
    support = sum(votes[d] for d in nearby(winner))
    period = sum(d * votes[d] for d in nearby(winner)) / support
    confidence = min(1.0, support / max(4, len(peaks)-1))
    if support < 2 or confidence < .45:
        return empty
    contrast = median(rise / envelope[i] for i, rise in peaks)
    bpm = min(185.0, max(60.0, 60 * rate / period))
    return dict(tempoBpm=round(bpm, 1), tempoConfidence=round(confidence, 3),
                pulse=round(min(1.0, confidence * contrast), 3))
