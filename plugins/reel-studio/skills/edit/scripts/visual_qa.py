"""Inspect pictures in a finished local video and optionally check its full v2 timeline."""
import argparse
import collections
import json
import math
from pathlib import Path
import subprocess

from PIL import Image, ImageChops, ImageFilter

import brief_report
import compositor
import project as timeline
from tracks import bus

# Keep the same asymmetric margins as the editor’s #guides overlay.
SAFE = (.07, .10, .88, .82)
_MAX_ISSUES = 256
_MAX_IMAGES = 12
_MAX_SAMPLES = 120000
_SEVERITY = ("error", "warning", "info")


def _issue(code, start, end, severity, confidence, message, evidence, clip=None):
    item = dict(code=code, start=round(start, 6), end=round(end, 6),
                severity=severity, confidence=confidence, message=message, evidence=evidence)
    if clip is not None:
        item["clipId"] = clip["id"]
    return item


class _Findings:
    """Bound memory while preserving errors over less certain findings."""
    def __init__(self):
        self.items = {k: [] for k in _SEVERITY}
        self.counts = collections.Counter()

    def add(self, item):
        level = item["severity"]
        self.counts[level] += 1
        if len(self.items[level]) < _MAX_ISSUES:
            self.items[level].append(item)

    def finish(self):
        issues = sorted((i for k in _SEVERITY for i in self.items[k]),
                        key=lambda i: (_SEVERITY.index(i["severity"]), i["start"]))[:_MAX_ISSUES]
        total = sum(self.counts.values())
        summary = dict(total=total, errors=self.counts["error"], warnings=self.counts["warning"],
                       info=self.counts["info"], truncated=total > len(issues))
        return sorted(issues, key=lambda i: i["start"]), summary


def _title_geometry(clip, width, height):
    pixels, size, _ = compositor._text(clip, width)
    alpha = Image.frombytes("RGBA", size, pixels).getchannel("A")
    bounds = alpha.getbbox()
    if not bounds:
        raise ValueError("Text did not produce visible glyphs")
    x0, y0, x1, y1 = bounds
    corners = [((a-size[0]/2)/2, (b-size[1]/2)/2) for a in (x0, x1) for b in (y0, y1)]
    curves = compositor._properties(clip)

    def at(t):
        x, y, scale, angle, opacity = (compositor._value(c, t) for c in curves[:5])
        co, si = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        xs = [x + (a*co-b*si)*scale/width for a, b in corners]
        ys = [y + (a*si+b*co)*scale/height for a, b in corners]
        up = clip.get("fadeIn", 0)
        down = clip.get("fadeOut", 0)
        opacity *= min(1, t/up if up else 1, (clip["duration"]-t)/down if down else 1)
        return (min(xs), min(ys), max(xs), max(ys)), opacity
    return at


def title_bounds(clip, width, height, t=None):
    """Normalized left, top, right, bottom of a title at a clip-local time in seconds."""
    return _title_geometry(clip, width, height)(clip["duration"]/2 if t is None else t)[0]


def _outside(box, area):
    return any(s*(a-b) > 1e-8 for a, b, s in zip(box, area, (-1, -1, 1, 1)))


def _overlap(a, b):
    def area(r):
        return max(0, r[2]-r[0])*max(0, r[3]-r[1])

    shared = (max(a[0], b[0], 0), max(a[1], b[1], 0), min(a[2], b[2], 1), min(a[3], b[3], 1))
    return area(shared)/max(1e-12, min(area(a), area(b)))


def _layout(project, duration, width, height, findings):
    raw, root = brief_report._load(project)
    if isinstance(raw, dict) and isinstance(raw.get("clips"), list) and len(raw["clips"]) > 4096:
        raise ValueError("Choose a timeline with at most 4096 clips")
    data = bus(timeline.validate(raw, root))
    fps = data["fps"]
    clips = sorted(data["clips"], key=lambda c: (c["at"], c["track"]))
    end = max(round((c["at"]+c["duration"])*fps) for c in clips)
    if abs(duration-end/fps) > 1/fps + .002:
        findings.add(_issue("duration_mismatch", 0, duration, "error", 1,
                            "Длительность файла отличается от полного проекта. Проверьте диапазон экспорта.",
                            dict(expected=end/fps, actual=duration)))
    visible = [c for c in clips if c["kind"] != "audio" and max(brief_report._channels(c, "opacity")) > 0]
    for gap in brief_report._gaps(visible, end, fps):
        start, length = gap["at"], gap["duration"]
        findings.add(_issue("visual_gap", start, start+length, "warning", .99,
                            "На таймлайне нет видимых слоёв. Проверьте паузу между кадрами.",
                            dict(frames=round(length*fps), fps=fps)))

    # Reproduce timeline.render's adjustment for an export size override.
    ratio = min(width/data["width"], height/data["height"])
    titles = []
    for c in visible:
        if c["kind"] != "text":
            continue
        if ratio != 1:
            c = dict(c, fontSize=min(1200, max(1, round(c["fontSize"]*ratio))))
        start, stop = c["at"], c["at"]+c["duration"]
        at = _title_geometry(c, width, height)
        # Exclude faded motion at the edges of intentional entrances and exits.
        box, opacity = at(c["duration"]/2)
        evidence = dict(bounds=[round(n, 6) for n in box], safe=list(SAFE))
        if opacity >= .1:
            if _outside(box, (0, 0, 1, 1)):
                findings.add(_issue("title_clipped", start, stop, "error", .97,
                                    "Часть текста за границей кадра. Подвиньте или уменьшите титр.", evidence, c))
            elif _outside(box, SAFE):
                findings.add(_issue("title_unsafe", start, stop, "warning", .9,
                                    "Титр выходит за безопасные поля. Его могут закрыть кнопки плеера.", evidence, c))

        titles = [pair for pair in titles if pair[0]["at"]+pair[0]["duration"] > start+.5/fps]
        if len(titles) >= 128:
            raise ValueError("Check at most 128 overlapping native titles at a time")
        for other, other_at in titles:
            until = min(stop, other["at"]+other["duration"])
            mid = (start+until)/2
            rect, opacity = at(mid-start)
            prior, prior_opacity = other_at(mid-other["at"])
            overlap = _overlap(rect, prior)
            if min(opacity, prior_opacity) >= .1 and overlap > .10:
                bottom, top = sorted((other, c), key=lambda x: x["track"])
                findings.add(_issue("title_collision", start, until, "warning", .85,
                                    "Два титра занимают одно место. Проверьте читаемость обоих.",
                                    dict(otherClipId=bottom["id"], overlap=round(overlap, 4)), top))
        titles.append((c, at))
    return data


def _frames(video, rate, size, indices=None):
    filters = ["setpts=PTS-STARTPTS", f"fps={rate:.8f}:eof_action=pass"]
    if indices:
        filters.append("select="+"+".join(f"eq(n\\,{n})" for n in sorted(indices)))
    mode = "rgb24" if indices else "gray"
    filters.extend([f"scale={size[0]}:{size[1]}:flags=area", f"format={mode}"])
    limit = len(indices) if indices else _MAX_SAMPLES + 1
    command = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-filter_threads", "2",
               "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm",
               "-threads", "2", "-i", str(video), "-map", "0:V:0", "-an", "-sn",
               "-vf", ",".join(filters), "-vsync", "0", "-frames:v", str(limit),
               "-f", "rawvideo", "-pix_fmt", mode, "pipe:1"]
    length = size[0]*size[1]*(3 if indices else 1)
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as reader:
        try:
            while True:
                pixels = reader.stdout.read(length)
                if not pixels:
                    break
                if len(pixels) != length:
                    raise ValueError("Incomplete frame in the export")
                yield Image.frombytes("RGB" if indices else "L", size, pixels)
            if reader.wait() != 0:
                raise ValueError("Could not decode the full video")
        finally:
            if reader.poll() is None:
                reader.kill()


def _scale(width, height, maximum):
    scale = min(1, maximum/max(width, height))
    return max(8, round(width*scale)), max(8, round(height*scale))


def _mean(hist, count):
    return sum(k*v for k, v in enumerate(hist) if v) / count


_LAPLACIAN = ImageFilter.Kernel((3, 3), (0, -1, 0, -1, 4, -1, 0, -1, 0), scale=1, offset=128)


def _picture(frame):
    hist = frame.histogram()
    w, h = frame.size
    count = w*h
    mean = _mean(hist, count)
    black = sum(hist[:13])/count
    white = sum(hist[248:])/count
    shadow = sum(hist[:36])/count
    evidence = dict(luma=round(mean, 2))
    if black >= .97:
        return "black", mean, dict(evidence, blackFraction=round(black, 4))
    if white >= .60 and mean >= 200:
        return "highlights", mean, dict(evidence, whiteFraction=round(white, 4))
    if shadow >= .85 and mean < 29:
        return "dark", mean, dict(evidence, shadowFraction=round(shadow, 4))
    deviation = math.sqrt(sum((k-mean)**2*v for k, v in enumerate(hist) if v)/count)
    if deviation < 2:
        return "flat", mean, dict(evidence, lumaDeviation=round(deviation, 3))
    if deviation >= 14:
        edges = frame.filter(_LAPLACIAN).crop((1, 1, w-1, h-1)).histogram()
        energy = math.sqrt(sum((k-128)**2*v for k, v in enumerate(edges) if v)/((w-2)*(h-2)))
        if energy < 3.2:
            return "blur", mean, dict(evidence, edgeEnergy=round(energy, 2))
    return None, mean, evidence


# Minimum run in seconds, severity and confidence in the signal, not the editor's intent.
_RULES = {
    "black": (.20, "warning", .99, "Почти чёрный экран. Проверьте склейку или затемнение."),
    "dark": (.55, "info", .75, "Много глубоких теней. Проверьте детали в тёмных областях."),
    "highlights": (.40, "warning", .82, "Светлые области почти белые. Проверьте потерю деталей."),
    "flat": (.75, "info", .75, "Кадр почти однотонный. Проверьте, не пропало ли изображение."),
    "blur": (.65, "info", .55, "Мало резких границ. Проверьте фокус и намеренное размытие."),
    "freeze": (1.25, "warning", .85, "Изображение почти не меняется. Проверьте стоп-кадр."),
}


def _scan(video, info, rate, project, findings):
    size = _scale(*info["size"], 160)
    count = size[0]*size[1]
    duration = info["seconds"]
    active = {}

    def record(code, i, evidence):
        if code not in active:
            active[code] = (i, evidence)

    def finish(code, i):
        if code not in active:
            return
        first, evidence = active.pop(code)
        start, end = first/rate, min(duration, i/rate)
        limit, severity, confidence, message = _RULES[code]
        if end-start+1e-6 < limit:
            return
        if code == "freeze" and project is not None:
            # Still title cards and photographs are expected to hold.
            if not any(c["kind"] == "video" and c["at"] < end and c["at"]+c["duration"] > start
                       for c in project["clips"]):
                return
        findings.add(_issue(code, start, end, severity, confidence, message, evidence))

    n = 0
    prev, prev_mean = None, None
    pulse = frozen = None
    max_pulse = max(1, round(.10*rate))
    for i, frame in enumerate(_frames(video, rate, size)):
        n = i+1
        if n > _MAX_SAMPLES:
            raise ValueError("Video exceeds bounded review length")
        kind, mean, evidence = _picture(frame)
        for code in list(active):
            if code != "freeze" and code != kind:
                finish(code, i)
        if kind:
            record(kind, i, evidence)
        if prev is not None:
            delta = ImageChops.difference(prev, frame).histogram()
            change = _mean(delta, count)
            stable = kind in (None, "blur") and change <= .2 and sum(delta[5:])/count < .002
            if frozen is not None and stable:
                # A continuous slow pan can have very small consecutive deltas.
                stable = _mean(ImageChops.difference(frozen, frame).histogram(), count) <= .8
            if stable:
                if frozen is None:
                    frozen = prev
                record("freeze", i-1, dict(meanFrameDelta=round(change, 3)))
            else:
                finish("freeze", i)
                frozen = None
            if pulse is not None:
                first, before, original, peak = pulse
                if abs(mean-original) <= 23 and _mean(ImageChops.difference(frame, before).histogram(), count) <= 35:
                    findings.add(_issue("flash", first/rate, min(i/rate, duration), "warning", .9,
                                        "Короткий скачок яркости. Проверьте одиночный кадр или вспышку.",
                                        dict(lumaJump=round(peak, 2), samples=i-first)))
                    pulse = None
                elif i-first >= max_pulse:
                    pulse = None
            if pulse is None and abs(mean-prev_mean) >= 70 and rate >= 8:
                pulse = (i, prev, prev_mean, abs(mean-prev_mean))
        prev, prev_mean = frame, mean
    if not n:
        raise ValueError("No complete video frames found")
    if abs(n/rate-duration) > max(.15, 2/rate):
        raise ValueError("Decoded duration disagrees with video metadata. Check the export.")
    for code in list(active):
        finish(code, n)
    return n


def _evidence(video, report, out):
    rate = report["sampleFps"]
    selected = {}
    for item in sorted(report["issues"], key=lambda i: _SEVERITY.index(i["severity"])):
        mid = (item["start"]+item["end"])/2
        if mid >= report["duration"]:
            continue
        index = min(report["samples"]-1, int(mid*rate))
        if index in selected or len(selected) < _MAX_IMAGES:
            selected.setdefault(index, []).append(item)
    if selected:
        size = _scale(report["width"], report["height"], 420)
        frames = _frames(video, rate, size, selected)
        for i, image in enumerate(frames):
            index = sorted(selected)[i]
            name = f"frame-{i+1:02}.jpg"
            with (out/name).open("xb") as file:
                image.save(file, format="JPEG", quality=86)
            for item in selected[index]:
                item.update(image=name, imageTime=round(index/rate, 6))


def analyze(video, project=None, *, out=None):
    """Read an export, optionally with its full editable project. Never edit either input."""
    video = Path(video).expanduser().resolve(strict=True)
    if out is not None:
        out = Path(out).expanduser()
        if out.exists() or out.is_symlink():
            raise FileExistsError("Choose a new directory for the visual report")
    try:
        info = brief_report._probe(video)
    except (StopIteration, subprocess.SubprocessError, KeyError, TypeError, ZeroDivisionError) as error:
        raise ValueError("Choose a local MP4, MOV or WebM video") from error
    duration = info["seconds"]
    width, height = info["size"]
    if not (0 < duration <= 10800 and 0 < width <= 8192 and 0 < height <= 8192):
        raise ValueError("Choose a video up to three hours and 8192 pixels per side")
    rate = min(60, max(1, info["fps"] or 30), (_MAX_SAMPLES-1)/duration)
    findings = _Findings()
    edit = _layout(project, duration, width, height, findings) if project is not None else None
    samples = _scan(video, info, rate, edit, findings)
    issues, summary = findings.finish()
    report = dict(duration=duration, width=width, height=height, fps=info["fps"],
                  sampleFps=rate, samples=samples, issues=issues, summary=summary,
                  status="review" if issues else "clear", project=project is not None)
    if out is not None:
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
        _evidence(video, report, out)
        with (out/"report.json").open("x", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False, allow_nan=False, indent=2)
            file.write("\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--project", type=Path, help="Full project for title and gap checks")
    parser.add_argument("--out", type=Path, help="Fresh report directory with frame evidence")
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(args.video, args.project, out=args.out), ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
