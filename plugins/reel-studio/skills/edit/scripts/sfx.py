"""Generate original non-musical sound effects as stereo 48 kHz WAV files."""
import argparse
import array
import json
import math
import os
import random
import sys
import tempfile
import wave
from pathlib import Path

RATE = 48000
LIBRARY = {
    "whoosh": ("Свист воздуха", 0.6),
    "click": ("Щелчок мыши", 0.1),
    "shutter": ("Затвор камеры", 0.4),
    "wind": ("Ветер", 4.0),
    "impact": ("Глухой удар", 0.8),
    "paper": ("Шорох бумаги", 0.7),
    "rain": ("Дождь", 4.0),
    "switch": ("Выключатель", 0.2),
}


def catalog():
    """Fresh records suitable for JSON, in display order."""
    return [dict(id=key, name=name, duration=seconds)
            for key, (name, seconds) in LIBRARY.items()]


def _pulses(effect, rng):
    # Relative onset, decay length and amplitude of irregular mechanical transients.
    if effect == "paper":
        return [(rng.random() * .94, rng.uniform(.009, .047), rng.uniform(.15, .95))
                for _ in range(34)]
    return {
        "shutter": [(.02, .05, 1), (.12, .09, .65), (.41, .062, .94), (.53, .10, .45)],
        "click": [(.035, .066, 1), (.28, .10, .36)],
        "switch": [(.01, .12, .32), (.18, .07, 1), (.27, .14, .65)],
    }.get(effect, [])


def _texture(effect, count, rng):
    transients = array.array("f", [0.0]) * count
    for start, decay, level in _pulses(effect, rng):
        a = round(count * start)
        length = max(1, round(count * decay))
        attenuation = math.exp(-1 / length)
        for i in range(a, min(a + length * 7, count)):
            transients[i] += level
            level *= attenuation
    # Correlated center, independent edges. Pan only the moving gust.
    low = mid = slow = drops = sweep = 0.0
    data = array.array("f")
    edge = min(180, count // 10)
    for i in range(count):
        u, t = i / count, i / RATE
        noise = rng.uniform(-1, 1)
        low += .027 * (noise - low)
        mid += .32 * (noise - mid)
        slow += .006 * (noise - slow)
        pan, width = 0, .08
        if effect == "whoosh":
            strength = math.exp(-((u - .53) / .205) ** 2)
            sweep += (.017 + .32 * strength ** 2) * (noise - sweep)
            center = strength * (sweep - slow + low)
            pan, width = 1.65 * (u - .50), .055 * strength
        elif effect == "impact":
            center = (8 * slow + 1.5 * low) * math.exp(-5.6 * u) + mid * math.exp(-55 * u)
            width = .09 * math.exp(-16 * u)
        elif effect == "rain":
            if rng.random() < 65 / RATE:
                drops = rng.uniform(.08, .74)
            drops *= .988
            center = .25 * mid + (noise - mid) * (.065 + drops)
            width = .095 + .32 * drops
        elif effect == "wind":
            gust = .66 + .19 * math.sin(t * 3.7) + .11 * math.sin(t * 8.13)
            center = (2 * slow + low + .04 * mid) * gust
            width = .01 * gust
        else:
            body = {"click": .08, "switch": 1.8, "shutter": .91, "paper": .12}[effect]
            center = transients[i] * ((noise - mid if effect == "paper" else mid) + body * low)
            width *= transients[i]
        fade = min(1.0, i / edge, (count - 1 - i) / edge)
        side = width * rng.uniform(-1, 1)
        data.append(fade * ((1 - pan) * center + side))
        data.append(fade * ((1 + pan) * center - side))
    return data


def create(effect, output, duration=None, seed=0, gain_db=-6):
    """Write a new file, peak normalized in dBFS. Never replace existing media."""
    if effect not in LIBRARY:
        raise ValueError("Unknown sound effect")
    seconds = LIBRARY[effect][1] if duration is None else float(duration)
    if not .05 <= seconds <= 30 or not -60 <= gain_db <= 0:
        raise ValueError("Choose 0.05–30 seconds and a peak from -60 to 0 dBFS")
    path = Path(output).expanduser().absolute()
    if path.suffix.lower() != ".wav":
        raise ValueError("Use a .wav output path")
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    samples = _texture(effect, round(seconds * RATE), random.Random(seed))
    scale = 32767 * 10 ** (gain_db / 20) / max(map(abs, samples))
    pcm = array.array("h", (round(x * scale) for x in samples))
    if sys.byteorder == "big":
        pcm.byteswap()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staging = Path(temp) / "audio.wav"
        with wave.open(str(staging), "wb") as stream:
            stream.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
            stream.writeframes(pcm.tobytes())
        os.link(staging, path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("list", help="Print names and default durations as JSON")
    make = modes.add_parser("make", help="Create one local sound effect")
    make.add_argument("effect", choices=LIBRARY)
    make.add_argument("-o", "--out", type=Path, required=True)
    make.add_argument("--duration", type=float, help="Override duration in seconds")
    make.add_argument("--seed", type=int, default=0)
    make.add_argument("--gain-db", type=float, default=-6, help="Target peak in dBFS")
    args = parser.parse_args()
    if args.action == "list":
        print(json.dumps(catalog(), indent=2, ensure_ascii=False))
        return
    try:
        print(create(args.effect, args.out, args.duration, args.seed, args.gain_db))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
