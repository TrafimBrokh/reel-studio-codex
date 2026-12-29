"""Reversible, clip-local audio processing for the loopback editor."""
import math
import os
import random
import secrets
import subprocess
import tempfile
from array import array
from pathlib import Path

from mix import HZ, tempo
from project import integer, number
from voice_clean import INPUT, info

# The editor builds the sliders from the same limits used to validate requests.
# key, label, min, max, initial, step, unit
CONTROLS = [
    ("bass", "Низ · 100 Гц", -15, 15, 0, 1, "дБ"),
    ("mid", "Середина · 1 кГц", -15, 15, 0, 1, "дБ"),
    ("treble", "Верх · 8 кГц", -15, 15, 0, 1, "дБ"),
    ("highpass", "Срез ниже", 0, 2000, 0, 10, "Гц"),
    ("lowpass", "Срез выше", 0, 20000, 0, 100, "Гц"),
    ("ratio", "Компрессия", 1, 20, 1, 1, "∶1"),
    ("threshold", "Порог", -50, 0, -18, 1, "дБ"),
    ("attack", "Атака", 1, 100, 10, 1, "мс"),
    ("release", "Восстановление", 20, 1000, 150, 10, "мс"),
    ("reverb", "Реверберация", 0, 100, 0, 1, "%"),
    ("decay", "Затухание", 200, 2000, 800, 50, "мс"),
    ("echo", "Эхо", 0, 90, 0, 1, "%"),
    ("delay", "Задержка эха", 40, 800, 300, 10, "мс"),
]


def settings(values):
    if not isinstance(values, dict) or set(values) - {row[0] for row in CONTROLS}:
        raise ValueError("Неизвестный параметр звука")
    result = {}
    for key, label, low, high, default, step, _ in CONTROLS:
        value = integer(values.get(key, default), low, high, label)
        if (value - low) % step:
            raise ValueError(f"{label} · шаг {step}")
        result[key] = value
    if 0 < result["lowpass"] <= result["highpass"]:
        raise ValueError("Верхняя граница должна быть выше нижней")
    return result


def active(p):
    return p["ratio"] > 1 or any(p[k] for k in ("bass", "mid", "treble", "highpass", "lowpass", "reverb", "echo"))


def room(path, decay, amount):
    """Mono convolution kernel with a direct path and diffuse, decaying reflections."""
    rng = random.Random(37)
    length = round(HZ * decay / 1000)
    # A short pre-delay separates the direct sound from the first reflections.
    tail = [rng.uniform(-1, 1) * math.exp(-6.908*i/length) for i in range(length)]
    scale = amount / 100 / math.sqrt(sum(x*x for x in tail))
    impulse = array("f", [1] + [0]*575)
    impulse.extend(x * scale for x in tail)
    with path.open("xb") as file:
        impulse.tofile(file)


def process(source, out, p, preview=None):
    sound, picture, start, duration = info(source)
    if not 0 < duration <= 86400:
        raise ValueError("Поддерживаются файлы до 24 часов")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-n", "-xerror", "-filter_complex_threads", "1"]
    speed, trim, seconds = 1, 0, duration
    if preview:
        offset, seconds, speed = preview
        # Include the recent signal history for the compressor and tails.
        seek = max(0, offset - 4)
        trim = offset - seek
        duration = trim + seconds * speed
        cmd += ["-ss", f"{seek:.9f}", "-t", f"{duration:.9f}"]
    else:
        cmd += ["-copyts", "-itsoffset", f"{-start:.9f}"]
    cmd += [*INPUT, "-i", str(source)]
    samples = round(duration * HZ)
    filters = ["aresample=48000:async=1:first_pts=0", "aformat=sample_fmts=fltp:channel_layouts=stereo",
               f"apad=whole_len={samples}", f"atrim=end_sample={samples}"]
    for key in ("highpass", "lowpass"):
        if p[key]:
            filters.append(f"{key}=f={p[key]}")
    for key, effect in (("bass", "bass=f=100"), ("mid", "equalizer=f=1000:t=q:w=1"),
                        ("treble", "treble=f=8000")):
        if p[key]:
            filters.append(f"{effect}:g={p[key]}")
    if p["ratio"] > 1:
        filters.append(f"acompressor=threshold={10**(p['threshold']/20):.9f}:ratio={p['ratio']}"
                       f":attack={p['attack']}:release={p['release']}")
    if p["reverb"]:
        impulse = out.parent/"room.f32"
        room(impulse, p["decay"], p["reverb"])
        cmd += ["-f", "f32le", "-ar", str(HZ), "-ac", "1", "-i", str(impulse)]
        filters[-1] += "[dry];[dry][1:a]afir=irfmt=mono:irnorm=-1"
    if p["echo"]:
        delay, level = p["delay"], p["echo"]/100
        filters.append(f"aecho=1:1:{delay}|{2*delay}:{level:.5f}|{level*level:.5f}")
    if active(p):
        filters.append("alimiter=limit=0.95:level=0:latency=1")
    if preview:
        filters += [f"atrim=start_sample={round(trim*HZ)}:end_sample={samples}",
                    "asetpts=N/SR/TB", *tempo(speed)]
    total = round(seconds * HZ)
    filters += [f"apad=whole_len={total}", f"atrim=end_sample={total}", "asetpts=N/SR/TB"]
    graph = f"[0:{sound['index']}]" + ",".join(filters) + "[fx]"
    cmd += ["-filter_complex", graph]
    if not preview and out.suffix != ".wav":
        cmd += ["-map", f"0:{picture['index']}", "-c:v", "copy"]
    codec = ["-c:a", "aac", "-b:a", "192k"] if out.suffix in (".mp4", ".mov") else [
        "-c:a", "pcm_s16le" if preview else "pcm_s24le"]
    cmd += ["-map", "[fx]", *codec, "-map_metadata", "-1", "-map_chapters", "-1", str(out)]
    result = subprocess.run(cmd, capture_output=True, timeout=60 if preview else 1800)
    if result.returncode:
        raise ValueError("Ошибка FFmpeg · " + result.stderr.decode(errors="replace")[-420:])


def approved(session, path, kind):
    """Never import an arbitrary path from clip metadata, including on restart."""
    item = session.assets.get(path) if isinstance(path, str) else None
    if not item or item["kind"] != kind or kind not in ("audio", "video") or not item["audio"]:
        raise ValueError("Выберите клип со звуком из медиатеки. Проверьте доступность исходника.")
    registered = session.files[item["src"]]
    file = getattr(registered, "src", registered)  # A browser proxy can wrap the source.
    if file.resolve(strict=True) != file or (session.root/path).resolve(strict=True) != file:
        raise ValueError("Файл изменился. Откройте проект заново.")
    return file


def store(session, file, prefix):
    with file.open("rb") as stream:
        return session.upload(prefix + secrets.token_hex(8) + file.suffix.lower(),
                              stream, os.fstat(stream.fileno()).st_size)["path"]


def handle(session, data):
    if set(data) - {"project", "id", "action", "values", "position"}:
        raise ValueError("Неизвестные параметры запроса")
    action, project = data["action"], data["project"]
    clip = next((c for c in project["clips"] if c["id"] == data["id"]), None)
    if not clip:
        raise ValueError("Выберите клип со звуком")
    kind = clip["kind"]
    approved(session, clip.get("path"), kind)
    old = clip.get("audioFx", {})
    if not isinstance(old, dict):
        raise ValueError("Повреждены настройки звука")
    # An unrelated source replacement can retain stale clip extension fields.
    if old.get("rendered", clip["path"]) != clip["path"]:
        old = {}
    source = old.get("source", clip["path"])
    file = approved(session, source, kind)
    if action == "controls":
        return {"controls": CONTROLS, "values": settings(old.get("values", {}))}
    if action not in ("preview", "apply", "reset"):
        raise ValueError("Неизвестное действие")
    p = settings(data.get("values", {}))
    if action == "preview":
        at = number(data.get("position", clip["at"]), 0, 172800, "position")
        delta = at - clip["at"]
        if not 0 <= delta < clip["duration"]:
            delta = 0
        speed = number(clip.get("speed", 1), .25, 4, "speed")
        offset = clip.get("offset", 0) + delta * speed
        seconds = min(8, clip["duration"] - delta)
        with tempfile.TemporaryDirectory(dir=session.cache) as temp:
            out = Path(temp)/"preview.wav"
            process(file, out, p, (offset, seconds, speed))
            wav = session.cache/("fx-" + secrets.token_hex(12) + ".wav")
            out.rename(wav)
            with session.lock:
                urls = getattr(session, "_audiofx_urls", [])
                urls.append(session.serve(wav))
                if len(urls) > 8:
                    session.files.pop(urls.pop(0)).unlink(missing_ok=True)
                session._audiofx_urls = urls
                return {"src": urls[-1]}

    updated = dict(clip)
    if action == "reset" or not active(p):
        original = old.get("original")
        if isinstance(original, str) and original in session.assets:
            approved(session, original, kind)
            source = original
        updated["path"] = source
        updated.pop("audioFx", None)
    else:
        suffix = ".wav" if kind == "audio" else {
            ".mov": ".mov", ".mp4": ".mp4", ".m4v": ".mp4"}.get(file.suffix.lower(), ".mkv")
        with tempfile.TemporaryDirectory(dir=session.storage) as temp:
            out = Path(temp)/("processed" + suffix)
            process(file, out, p)
            # session.upload persists the import list. External dry media must
            # remain editable after the last timeline reference is replaced.
            if file.parent != session.storage:
                source = store(session, file, "original-")
            updated["path"] = store(session, out, "audio-fx-")
        updated["audioFx"] = dict(source=source, values=p, rendered=updated["path"],
                                  original=old.get("original", clip["path"]))
    result = dict(project, clips=[updated if c is clip else c for c in project["clips"]])
    session.check(result)
    return {"project": result}
