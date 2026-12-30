"""Estimate a single repeating pitch in a short mono PCM speech frame."""
from math import ceil
from operator import mul


_LOW_HZ = 70.0
_HIGH_HZ = 400.0
_MIN_PERIODICITY = 0.50


def pitch(frame, rate):
    """Return (Hz or None, periodicity) for signed int16 samples, typically 50 ms.

    Periodicity is a normalised correlation score, not a speech probability.
    A steady hum can also score highly. Apply a separate activity gate.
    """
    n = len(frame)
    if rate <= 2 * _HIGH_HZ or n < ceil(2 * rate / _LOW_HZ):
        return None, 0.0

    # Remove DC and soften high-frequency noise with a three-sample triangle.
    centre = sum(frame) / n
    samples = [(a + 2 * b + c) * 0.25 - centre
               for a, b, c in zip(frame, frame[1:], frame[2:])]
    n = len(samples)
    energy = [0.0]
    for x in samples:
        energy.append(energy[-1] + x * x)
    if energy[-1] <= n:
        return None, 0.0

    # Normalise each lag by the energies of its two overlapping windows.
    # Include short lags so an above-range tone is not read as its suboctave.
    scores = [1.0]
    for lag in range(1, ceil(rate / _LOW_HZ) + 2):
        denom = energy[n - lag] + (energy[n] - energy[lag])
        dot = sum(map(mul, samples, samples[lag:]))
        scores.append(2 * dot / denom if denom else 0.0)

    peaks = []
    for lag in range(1, len(scores) - 1):
        left, top, right = scores[lag - 1:lag + 2]
        if left < top >= right and top > 0:
            # Parabolic interpolation limits rounding bias at high pitches.
            offset = 0.5 * (left - right) / (left - 2 * top + right)
            strength = min(1.0, top + 0.25 * offset * (right - left))
            peaks.append((lag + offset, strength))
    best = max((s for _, s in peaks), default=0.0)
    # Prefer the shortest near-best period. Later peaks may just be repeats,
    # while a strong harmonic can produce a weaker early peak.
    threshold = max(_MIN_PERIODICITY, 0.95 * best)
    for period, strength in peaks:
        if strength >= threshold:
            hz = rate / period
            if _LOW_HZ - 0.5 <= hz <= _HIGH_HZ + 0.5:
                return max(_LOW_HZ, min(_HIGH_HZ, hz)), strength
            return None, strength
    return None, best
