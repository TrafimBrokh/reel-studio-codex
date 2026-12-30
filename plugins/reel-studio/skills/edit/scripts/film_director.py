"""Inspect the visual and sonic rhythm of a local export without editing its contents."""
import argparse
import json
import math
import os
import re
import subprocess
from pathlib import Path
from statistics import fmean, median

from PIL import Image, ImageChops, ImageStat

from project import integer, number
from reel import local
from tracks import clean_states

FPS = 6
SIDE = 48
FRAME_BYTES = SIDE * SIDE * 3
MAX_SECONDS = 1800
INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm"]
BOX = Image.Resampling.BOX


def _probe(path):
    probe = subprocess.run(["ffprobe", "-v", "error", *INPUT, "-show_format", "-show_streams",
                            "-of", "json", str(path)], capture_output=True, timeout=30)
    if probe.returncode:
        raise ValueError("Choose a local MP4, MOV or WebM export")
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video or not all(0 < video.get(k, 0) <= 8192 for k in ("width", "height")):
        raise ValueError("Choose a video up to 8192 pixels on each side")
    seconds = float(video.get("duration") or data.get("format", {}).get("duration") or 0)
    if not .001 <= seconds <= MAX_SECONDS:
        raise ValueError("Use a finished video of up to 30 minutes")
    return round(seconds, 6), any(s["codec_type"] == "audio" for s in streams)


def _decode(path, duration, filters):
    command = ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", "2",
               "-filter_threads", "1", *INPUT, "-i", str(path), *filters]
    proc = subprocess.run(command, capture_output=True, timeout=max(60, duration * 2))
    if proc.returncode:
        raise ValueError("Could not decode the export. Check the picture and sound tracks.")
    return proc.stdout


def _sound(path, duration):
    # Timestamp alignment preserves a delayed first packet. RMS uses all channels
    # directly, so opposite-polarity stereo does not disappear in a mono sum.
    graph = (f"aresample=16000:async=1:first_pts=0,atrim=duration={duration},"
             "aformat=sample_fmts=fltp,asetnsamples=n=1600:p=0,"
             "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level,"
             "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-")
    output = _decode(path, duration, ["-map", "0:a:0", "-af", graph, "-f", "null", "-"])
    levels = [max(-80., min(0., float(x))) for x in
              re.findall(rb"lavfi\.astats\.Overall\.RMS_level=([^\s]+)", output)]
    n = math.ceil(duration * 10)
    return (levels + [-80.] * max(0, n - len(levels)))[:n]


def _composition(image, light):
    # Estimate focus with local gradients and distance from the median colour.
    # Work in normalized frame coordinates. Exclude artificial borders.
    grid = (6, 6)
    tile = image.resize(grid, BOX)
    typical = Image.new("RGB", grid, tuple(ImageStat.Stat(tile).median))
    contrast = ImageChops.difference(tile, typical).convert("L")
    edges = ImageChops.lighter(
        ImageChops.difference(light, ImageChops.offset(light, 1, 0)),
        ImageChops.difference(light, ImageChops.offset(light, 0, 1)),
    ).crop((1, 1, SIDE, SIDE)).resize(grid, BOX)
    detail, colors = list(edges.tobytes()), list(contrast.tobytes())
    scores = [max(0, g - 2) + .16 * max(0, c - 12) for g, c in zip(detail, colors)]
    mass = sum(scores)
    x = y = None
    if mass > 10:
        x = sum((i % 6 + .5) * w for i, w in enumerate(scores)) / (6 * mass)
        y = sum((i // 6 + .5) * w for i, w in enumerate(scores)) / (6 * mass)
    return x, y, sum(g <= 4 for g in detail) / len(detail)


def _picture(path, duration):
    graph = f"fps={FPS}:start_time=0:round=up:eof_action=pass,scale={SIDE}:{SIDE}:flags=area"
    limit = math.ceil(duration * FPS)
    data = _decode(path, duration, ["-map", "0:V:0", "-vf", graph, "-frames:v", str(limit),
                                    "-pix_fmt", "rgb24", "-threads:v", "1", "-f", "rawvideo", "-"])
    if not data or len(data) % FRAME_BYTES or len(data) // FRAME_BYTES < limit - 1:
        raise ValueError("Incomplete video stream. Check the reported export duration.")
    samples = []
    previous = None
    for pos in range(0, len(data), FRAME_BYTES):
        image = Image.frombytes("RGB", (SIDE, SIDE), data[pos:pos + FRAME_BYTES])
        light = image.convert("L")
        x, y, space = _composition(image, light)
        mean = ImageStat.Stat(image).mean
        brightness = ImageStat.Stat(light)
        delta = fraction = 0.
        if previous is not None:
            diff = ImageChops.difference(image, previous)
            delta = fmean(ImageStat.Stat(diff).mean)
            fraction = sum(diff.convert("L").histogram()[18:]) / (SIDE * SIDE)
        samples.append(dict(x=x, y=y, space=space, light=brightness.mean[0],
                            contrast=brightness.stddev[0], warmth=mean[0]-mean[2],
                            delta=delta, changed=fraction, cut=False))
        previous = image
    # Require a change over much of the frame and a spike relative to nearby
    # motion. A fast pan should not count as a new shot at every sample.
    for i, sample in enumerate(samples[1:], 1):
        neighbors = samples[max(1, i-3):i] + samples[i+1:i+4]
        floor = median(s["delta"] for s in neighbors) if neighbors else 0
        sample["cut"] = (sample["changed"] > .5 and
                         sample["delta"] >= max(18, min(70, 2.2 * floor)))
    return samples


def _project_info(project, duration):
    """Use placement only. Never read project media, names or caption contents into the report."""
    if project is None:
        return [], None
    if isinstance(project, dict):
        data = project
    else:
        path = local(project)
        if path.stat().st_size > 8 * 1024**2:
            raise ValueError("Choose a project JSON file up to 8 MiB")
        data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or data.get("version") != 2 or not isinstance(data.get("clips"), list):
        raise ValueError("Expected a Reel Studio v2 project")
    if not 1 <= len(data["clips"]) <= 512:
        raise ValueError("Expected 1 to 512 clips")
    settings = clean_states(data)
    placements = []
    end = 0.
    for index, c in enumerate(data["clips"], 1):
        if not isinstance(c, dict) or c.get("kind") not in ("video", "image", "text", "audio", "shape"):
            raise ValueError("Invalid project clip")
        start = number(c.get("at"), 0, 86400, "at")
        length = number(c.get("duration"), .001, 86400, "duration")
        track = integer(c.get("track"), 0, 31, "track")
        end = max(end, start + length)
        if c["kind"] == "audio" or settings.get(str(track), {}).get("hidden"):
            continue
        if c.get("opacity") == 0 and not c.get("keyframes"):
            continue
        text = c.get("text") if c["kind"] == "text" else None
        chars = len("".join(text.split())) if isinstance(text, str) else 0
        placements.append(dict(start=start, end=start + length, number=index, chars=chars))
    if abs(end - duration) > .1:
        return [], False
    return placements, True


def _score(value):
    return min(100, max(0, round(value)))


def _tone(energy, light, warmth, contrast):
    if energy >= 62:
        return "Напряжённый ритм" if light < 90 or contrast >= 70 else "Энергичный подъём"
    if light < 60:
        return "Тёмная пауза" if energy < 22 else "Сдержанное напряжение"
    if warmth >= 18:
        return "Тёплый покой" if energy < 22 else "Тёплое оживление"
    if warmth <= -18:
        return "Прохладная тишина" if energy < 22 else "Холодная динамика"
    return "Спокойная пауза" if energy < 22 else "Ровное движение"


def _focus(samples):
    centers = [p for p in samples if p["x"] is not None]
    space = fmean(p["space"] for p in samples)
    x = y = None
    if len(centers) < len(samples) / 2:
        label = "Слабый контраст деталей"
    else:
        x = round(median(p["x"] for p in centers), 3)
        y = round(median(p["y"] for p in centers), 3)
        label = ("Акцент слева" if x < .38 else "Акцент справа" if x > .62 else
                 "Акцент вверху" if y < .38 else "Акцент внизу" if y > .62 else
                 "Детали распределены по центру")
    if space < .2:
        label += ", плотный кадр"
    elif space >= .6 and x is not None:
        label += ", много свободного места"
    return dict(focusX=x, focusY=y, negativeSpace=round(space, 3), composition=label)


def _segment(start, end, samples, sound):
    # Exclude detected cuts from the motion score. Sound is optional and its
    # amplitude is deliberately capped so turning up gain cannot dominate.
    rate = sum(p["cut"] for p in samples) / (end - start)
    motion = [p["delta"] for p in samples if not p["cut"]]
    movement = _score(100 * (1 - math.exp(-max(0, fmean(motion or [0]) - .35) / 8)))
    contrast = fmean(p["contrast"] for p in samples)
    light = fmean(p["light"] for p in samples)
    warmth = fmean(p["warmth"] for p in samples)
    db, sound_level, modulation = None, 0, 0
    if sound:
        db = round(10 * math.log10(fmean(10**(level/10) for level in sound)), 1)
        sound_level = _score((db + 48) * 3.5)
        changes = [abs(max(a, -50) - max(b, -50)) for a, b in zip(sound, sound[1:])]
        modulation = _score(fmean(changes or [0]) * 12)
    tempo = _score(rate * 55)
    energy = _score(.5 * movement + .25 * tempo + .15 * sound_level + .1 * modulation)
    # This is an editorial index. Very frequent changes can obscure a shot
    # even when the energy is high.
    load = min(45, max(0, rate - 2) * 18)
    attention = _score(15 + .27 * movement + min(20, contrast / 2.5) + .18 * tempo
                       + .1 * sound_level + .1 * modulation - load)
    return dict(start=start, end=end, cuts=sum(p["cut"] for p in samples), motion=movement,
                brightness=round(light, 1), warmth=round(warmth, 1), contrast=round(contrast, 1),
                energy=energy, attention=attention, audioDb=db, audioVariation=modulation,
                emotion=_tone(energy, light, warmth, contrast), **_focus(samples))


def _runs(segments, condition):
    first = None
    for item in segments:
        if condition(item):
            if first is None:
                first = item["start"]
        elif first is not None:
            yield first, item["start"]
            first = None
    if first is not None:
        yield first, segments[-1]["end"]


def _review(duration, segments, placements, cut_times):
    tips = []

    def add(code, a, b, message, priority=1):
        ids = [p["number"] for p in placements if p["start"] < b and p["end"] > a]
        tips.append(dict(code=code, start=a, end=b, message=message, clipNumbers=ids,
                         priority=priority))

    def still(p):
        return p["motion"] < 6 and not p["cuts"]

    def quiet(p):
        return p["audioDb"] is None or p["audioDb"] < -48

    opening = [p for p in segments if p["start"] < 3]
    hook_end = opening[-1]["end"]
    if duration < 1:
        hook = "Меньше секунды материала для оценки начала."
    elif all(still(p) and quiet(p) for p in opening):
        hook = "Первые кадры статичны, звуковой акцент не обнаружен."
        candidate = max(segments, key=lambda p: p["attention"])
        change = (f"Сравните этот старт с фрагментом от {candidate['start']:.1f} с."
                  if candidate["attention"] - max(p["attention"] for p in opening) >= 20
                  else "Покажите результат или движение в первом кадре.")
        add("slow_open", 0, hook_end, change + " Проверьте, нужна ли пауза перед первой фразой.", 4)
    elif all(still(p) for p in opening):
        hook = "Начало держится на звуке, картинка почти не меняется."
        add("audio_open", 0, hook_end,
            "Проверьте первую фразу. Покажите её предмет крупнее или добавьте короткий титр.", 2)
    elif any(p["cuts"] for p in opening):
        hook = f"Первый заметный переход через {cut_times[0]:.1f} с."
    else:
        hook = "В первых кадрах есть движение."

    for a, b in _runs(segments, lambda p: still(p) and quiet(p)):
        if a > 0 and b - a >= 2:
            message = ("Проверьте длину финальной паузы. Попробуйте завершить ролик на последнем акценте."
                       if b == duration else
                       "Кадр и звук почти не меняются. Сократите паузу или покажите деталь крупным планом.")
            add("quiet_hold", a, b, message, 3)
    for a, b in _runs(segments, lambda p: still(p) and not quiet(p)):
        if b - a >= 5:
            add("sound_only", a, b, "Оставьте звук непрерывным, а поверх добавьте перебивку по смыслу.", 2)
    for a, b in _runs(segments, lambda p: p["cuts"] >= 3 * (p["end"] - p["start"])):
        add("fast_cuts", a, b,
            "Несколько смен плана подряд. Подержите ключевой кадр дольше для сравнения версий.", 3)
    for previous, current in zip(segments, segments[1:]):
        if (previous["attention"] - current["attention"] >= 25 and current["attention"] < 50
                and current["cuts"] < 3 and not still(current)):
            add("attention_dip", current["start"], current["end"],
                "После акцента стало меньше визуальных и звуковых сигналов. Сравните с версией "
                "без этой паузы и сохраните её, если она помогает понять сюжет.", 2)
    for a, b in _runs(segments, lambda p: p["focusX"] is not None and
                      (p["focusX"] < .2 or p["focusX"] > .8 or p["focusY"] < .16 or p["focusY"] > .84)):
        add("edge_focus", a, b,
            "Контрастные детали близко к краю. Проверьте обрезку и оставьте запас под интерфейс телефона.")
    for p in placements:
        length = p["end"] - p["start"]
        if p["chars"] >= 8 and p["chars"] > length * 20 and p["start"] < duration:
            add("reading_speed", round(p["start"], 6), min(round(p["end"], 6), duration),
                f"В титре больше 20 знаков в секунду. Разбейте фразу или оставьте её на экране "
                f"хотя бы {math.ceil(p['chars'] / 2) / 10:.1f} с.", 3)
    if duration >= 8 and max(p["energy"] for p in segments) - min(p["energy"] for p in segments) < 10:
        add("flat_arc", 0, duration,
            "Энергия почти постоянна. Проверьте вариант с паузой перед главным событием и сменой крупности.")
    if not tips and len(segments) > 1:
        peak = max(segments[1:], key=lambda p: p["energy"])
        if peak["energy"] > segments[0]["energy"] + 10:
            add("compare_opening", peak["start"], peak["end"],
                "Сравните текущий первый кадр с началом на этом акценте. Проверьте, понятна ли история.")
    tips.sort(key=lambda t: -t["priority"])
    return hook, sorted(tips[:24], key=lambda t: (t["start"], -t["priority"]))


def _summary(segments, duration, cut_times, hook):
    def average(key):
        return _score(sum(p[key] * (p["end"] - p["start"]) for p in segments) / duration)

    peak = max(segments, key=lambda p: p["energy"])
    start, end = segments[0], segments[-1]
    if len(segments) < 2:
        arc = "Один короткий фрагмент."
    elif peak["energy"] >= max(start["energy"], end["energy"]) + 15:
        arc = f"Подъём в середине, затем спад. Пик около {peak['start']:.1f} с."
    elif end["energy"] >= start["energy"] + 15:
        arc = "К финалу энергия возрастает."
    elif start["energy"] >= end["energy"] + 15:
        arc = "Активное начало сменяется более спокойным финалом."
    elif peak["energy"] - min(p["energy"] for p in segments) >= 15:
        arc = "Чередование акцентов и пауз."
    else:
        arc = "Энергия меняется плавно."
    if cut_times:
        pace = f"Средняя длина плана около {duration / (len(cut_times) + 1):.1f} с."
    else:
        pace = "Резких смен плана не обнаружено."
    focus = f"На пике энергии ({peak['start']:.1f} с) — {peak['composition'].lower()}."
    if peak["energy"] == min(p["energy"] for p in segments):
        focus = f"В начале — {start['composition'].lower()}."
    return dict(hook=hook, pace=pace, arc=arc, focus=focus, peak=peak["start"],
                attention=average("attention"), energy=average("energy"), cuts=len(cut_times),
                cutsPerMinute=round(len(cut_times) * 60 / duration, 1))


def analyze(video, project=None):
    """Return a time-coded assessment of the export. All times are in seconds."""
    path = local(video)
    duration, audio = _probe(path)
    placements, matches = _project_info(project, duration)
    frames = _picture(path, duration)
    sound = _sound(path, duration) if audio else []
    cuts = [round(i/FPS, 6) for i, sample in enumerate(frames) if sample["cut"]]
    width = max(1, math.ceil(duration / 600))
    bounds = list(range(0, math.ceil(duration), width))
    if len(bounds) > 1 and duration - bounds[-1] < .35:
        bounds.pop()
    bounds.append(duration)
    segments = []
    for a, b in zip(bounds, bounds[1:]):
        segments.append(_segment(a, b, frames[a*FPS:math.ceil(b*FPS)], sound[a*10:math.ceil(b*10)]))
    hook, tips = _review(duration, segments, placements, cuts)
    return dict(duration=duration, sampleFps=FPS, audio=audio, projectMatchesDuration=matches,
                attentionType="editorial_cues", summary=_summary(segments, duration, cuts, hook),
                cutTimes=cuts, segments=segments, recommendations=tips)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--project", type=Path, help="Optional matching v2 timeline for clip numbers and titles")
    parser.add_argument("--out", type=Path, help="Save a new JSON file instead of printing to stdout")
    args = parser.parse_args()
    try:
        text = json.dumps(analyze(args.video, args.project), ensure_ascii=False, indent=2, allow_nan=False)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with open(args.out, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as file:
                file.write(text + "\n")
        else:
            print(text)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
