"""Measure the opening of a caller-approved local audio track."""
import array
import math
from pathlib import Path
import subprocess
import sys

import project

RATE = 16000
HOP = RATE // 50
MAX_SECONDS = 90


def _decode(path, duration):
    if (path.is_symlink() or not path.is_file()
            or project.MEDIA.get(path.suffix.lower()[1:]) != "audio"):
        raise ValueError("Choose a regular local audio file")
    path = path.resolve(strict=True)
    info = project.media_info(path)
    if info["kind"] != "audio" or not info["audio"] or info["width"] or info["height"]:
        raise ValueError("Choose an audio track without video")

    # Trim by decoded samples as well as timestamps. Broken input timestamps
    # must not let a long track fill the output pipe beyond 90 seconds.
    count = int(min(duration, info["duration"], MAX_SECONDS) * RATE)
    if count < 1:
        raise ValueError("Analysis duration must cover at least one sample")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
           "-protocol_whitelist", "file", "-format_whitelist", "mov,wav,aiff,flac,ogg,mp3,aac",
           "-i", str(path), "-map", "0:a:0", "-vn", "-sn", "-dn",
           "-af", f"aresample={RATE},atrim=end_sample={count}",
           "-t", str(count / RATE), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
    try:
        raw = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=30, check=True).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Could not decode a local audio sample") from exc
    if not raw or len(raw) % 2 or len(raw) > 2 * count:
        raise ValueError("Invalid decoded audio sample size")
    samples = array.array("h", raw)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def signal(path: Path, duration: float) -> dict:
    """Return 20 ms RMS levels and summary statistics of a 16 kHz mono downmix.

    Brightness measures the energy of adjacent-sample differences relative to
    signal energy. A steady tone at f Hz scores approximately sin(pi * f / RATE).
    Clipping counts samples within 0.1% of full scale in the downmix.
    """
    if type(duration) not in (int, float) or duration <= 0 or not math.isfinite(duration):
        raise ValueError("Expected a finite positive duration in seconds")
    samples = _decode(path, duration)
    levels = []
    energy = differences = clipped = 0
    previous = samples[0]
    for start in range(0, len(samples), HOP):
        window = samples[start:start + HOP]
        power = 0
        for value in window:
            power += value * value
            delta = value - previous
            differences += delta * delta
            previous = value
            if abs(value) >= 32735:
                clipped += 1
        energy += power
        levels.append(math.sqrt(power / len(window)) / 32768)
    brightness = math.sqrt(differences / (4 * energy)) if energy else 0.0
    return dict(envelope=levels, brightness=brightness, analyzedSeconds=len(samples) / RATE,
                clippedFraction=clipped / len(samples))
