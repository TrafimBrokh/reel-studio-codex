"""Conservative acoustic cues for ranking a creator's approved audio locally."""
import math

from music_feel_rhythm import rhythm
from music_feel_signal import signal
import project


def _unit(x):
    return min(1, max(0, x))


def _level(envelope):
    # Frame RMS must be squared before averaging. Floor silence to keep valid JSON.
    power = sum(value * value for value in envelope) / len(envelope)
    return max(-96, 10 * math.log10(max(1e-10, power)))


def analyze_track(path, duration):
    """Describe acoustic character, with explicit limits on uncertain inferences."""
    sample = signal(path, duration)
    frames = sample.pop("envelope")
    beat = rhythm(frames)
    seconds = sample["analyzedSeconds"]
    level = _level(frames)
    third = max(1, len(frames)//3)
    change = _level(frames[-third:]) - _level(frames[:third])
    brightness, pulse = sample["brightness"], beat["pulse"]
    energy = .6 * _unit((level + 45)/35) + .25 * pulse + .15 * brightness

    # This is a reliability weight for measured features, not a calibrated probability.
    warnings, moods = [], []
    confidence = .8 * min(1, seconds/8) * _unit((level + 55)/20)
    if seconds < 1:
        warnings.append("Insufficient duration for a mood estimate")
        confidence = 0
    if level <= -55:
        warnings.append("Little or no audible signal")
        energy = confidence = 0
    if sample["clippedFraction"] > .01:
        warnings.append("Clipping may distort the estimate")
        confidence *= .5
    if seconds + .1 < duration:
        warnings.append("Only the opening section was measured")
    if beat["tempoBpm"] is None:
        warnings.append("No reliable periodic pulse")
    if confidence:
        if energy >= .58:
            moods.append("energetic")
        elif energy <= .48 and pulse < .45:
            moods.append("calm")
        if brightness >= .4:
            moods.append("bright")
        elif brightness < .15:
            moods.append("dark")
        if seconds >= 3:
            if abs(change) >= 5:
                moods.append("building" if change > 0 else "fading")
            elif abs(change) < 2 and abs(_level(frames[third:2*third]) - level) < 2:
                moods.append("steady")
    return dict(sample, **beat, method="signal-v1", rmsDb=round(level, 3),
                intensityChange=round(change, 3), energy=round(energy, 4),
                confidence=round(confidence, 4), moods=moods, warnings=warnings)


def read_analysis(saved):
    """Carry only bounded known fields from a previously analysed library."""
    data, sources = saved.get("analysis"), saved.get("sources")
    if (not isinstance(data, dict) or data.get("method") != "signal-v1"
            or not isinstance(sources, dict)
            or any(sources.get(k) not in ("manual", "analysis") for k in ("energy", "moods"))):
        raise ValueError("Invalid analysis provenance. Rebuild this music index")
    clean = dict(method="signal-v1")
    for key in ("confidence", "tempoConfidence", "brightness", "pulse", "clippedFraction", "energy"):
        clean[key] = project.number(data.get(key), 0, 1, key)
    clean["rmsDb"] = project.number(data.get("rmsDb"), -96, 0, "rmsDb")
    clean["intensityChange"] = project.number(data.get("intensityChange"), -96, 96, "intensityChange")
    clean["analyzedSeconds"] = project.number(data.get("analyzedSeconds"), 0, 90, "analyzedSeconds")
    bpm = data.get("tempoBpm")
    clean["tempoBpm"] = None if bpm is None else project.number(bpm, 1, 300, "tempoBpm")
    for key in ("moods", "warnings"):
        items = data.get(key)
        if not isinstance(items, list) or len(items) > 12:
            raise ValueError("Invalid analysis labels")
        clean[key] = [project.string(value, 120, key) for value in items]
    for key in ("energy", "moods"):
        if sources[key] == "analysis" and clean[key] != saved[key]:
            raise ValueError("Analysis and index disagree. Rebuild this music index")
    return dict(analysis=clean, sources={k: sources[k] for k in ("energy", "moods")})
