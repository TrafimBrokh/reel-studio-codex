"""Sample a local opening at four frames per second and prepare a review worksheet."""
import argparse
import array
from itertools import accumulate
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

from film_director import INPUT, MAX_SECONDS, _decode
from reel import local

MAX_REST = 180
PAGE = 32


def _rest_sheets(count):
    return ["rest.jpg" if i == 0 else f"rest-{i // PAGE + 1}.jpg"
            for i in range(0, count, PAGE)]


def _thumbs(paths):
    images = []
    for path in paths:
        with Image.open(path) as image:
            image.thumbnail((360, 360), Image.Resampling.LANCZOS)
            images.append(image.convert("RGB"))
    return images


def _timing(source):
    fields = ("format=start_time,duration:stream=codec_type,start_time,duration,width,height"
              ":stream_disposition=attached_pic")
    probe = subprocess.run(["ffprobe", "-v", "error", *INPUT, "-show_entries", fields,
                            "-of", "json", str(source)], capture_output=True, timeout=30)
    if probe.returncode:
        raise ValueError("Cannot read the local export")
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video or not all(0 < video.get(k, 0) <= 8192 for k in ("width", "height")):
        raise ValueError("Choose a video up to 8192 pixels on each side")
    container = data.get("format", {})
    origin = float(container.get("start_time", 0))
    delay = float(video.get("start_time", origin)) - origin
    duration = (float(video["duration"]) + delay if video.get("duration")
                else float(container.get("duration", 0)))
    if not .001 <= duration <= MAX_SECONDS or not math.isfinite(delay):
        raise ValueError("Use a finished video of up to 30 minutes")
    return round(duration, 6), round(max(0., delay), 6), any(s.get("codec_type") == "audio" for s in streams)


def _sample(source, folder, duration, delay, every):
    # Round source PTS up to select the picture already visible at each tick.
    # Skip ticks preceding a delayed picture. Never pad an audio intro with a still.
    first = math.ceil(delay * 4)
    if first >= 32:
        raise ValueError("No picture on the opening review grid")
    times = [i / 4 for i in range(first, 32)]
    count = len(times)
    graph = f"fps=4:start_time=0:round=up:eof_action=pass,select='gte(n,{first})"
    if every:
        times.extend(8 + i * every for i in range(MAX_REST))
        graph += f"*(lt(n,32)+not(mod(n-32,{4 * every})))"
    # Preserve display aspect even when the source has non-square pixels.
    graph += ("',scale='max(1,round(min(960,min(960,ih)*dar)))':"
              "'max(1,round(min(min(960,ih),960/dar)))',setsar=1")
    (folder / "frames").mkdir()
    result = subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-n", "-threads", "2",
        "-filter_threads", "1", *INPUT, "-i", str(source), "-map", "0:V:0", "-map_metadata", "-1",
        "-vf", graph, "-vsync", "0", "-frames:v", str(len(times)), "-q:v", "2",
        "-pix_fmt", "yuvj444p", "-start_number", "0", "frames/%03d.jpg",
    ], cwd=folder, capture_output=True, timeout=120)
    files = sorted((folder / "frames").glob("*.jpg"))
    # Container duration can run a fraction beyond the last picture.
    expected = sum(t < duration for t in times)
    if result.returncode or not files or len(files) < expected - 1:
        raise ValueError("Incomplete picture sequence. Check the export duration and video stream.")
    # Build one page at a time to bound decoded memory even on long films.
    times = times[:len(files)]
    images = _thumbs(files[:count])
    frames, visual = visual_metrics(images, times[:count])
    rest = [dict(time_s=t) for t in times[count:]]
    for frame, path in zip(frames + rest, files):
        frame["file"] = "frames/" + path.name
    write_sheet(images, times[:count], folder / "opening.jpg")
    for number, name in enumerate(_rest_sheets(len(rest))):
        start = count + number * PAGE
        write_sheet(_thumbs(files[start:start+PAGE]), times[start:start+PAGE], folder / name)
    return frames, visual, rest


def opening_audio(source, seconds, has_audio):
    """Measure the first audio stream on the opening timeline, preserving delayed starts."""
    result = dict(status="no_audio", onset_s=None, window_s=0.25, threshold_dbfs=-40,
                  windows_dbfs=[], note="No audio stream.")
    if not has_audio:
        return result
    result.update(status="unavailable", note="No opening audio samples could be measured.")
    # Keep both channels so opposite-phase stereo does not cancel in a mono sum.
    rate = 48000
    frames = round(seconds * rate)
    try:
        data = _decode(source, seconds, [
            "-map", "0:a:0", "-ac", "2", "-af", f"aresample={rate}:async=1:first_pts=0",
            "-t", f"{seconds:.6f}", "-fs", str(frames * 4), "-f", "s16le", "pipe:1",
        ])
    except (OSError, ValueError, subprocess.SubprocessError):
        return result
    if not data:
        return result
    samples = array.array("h", data[:frames * 4])
    if sys.byteorder == "big":
        samples.byteswap()
    step = int(rate * 2 * result["window_s"])
    for start in range(0, len(samples), step):
        block = samples[start:start + step]
        rms = math.sqrt(sum(x * x for x in block) / len(block)) / 32768
        db = max(-96.0, 20 * math.log10(max(rms, 1e-6)))
        result["windows_dbfs"].append(round(db, 1))
        if result["onset_s"] is None and db >= result["threshold_dbfs"]:
            result["onset_s"] = start / (2 * rate)
    result.update(status="ok", note="First stream, stereo RMS. Onset marks the start of the first "
                  "window reaching threshold. Music or noise can trigger it. Speech is unverified.")
    return result


def visual_metrics(images: list, times: list) -> tuple:
    """Measure opening thumbnails. Motion or flashes can resemble cuts.
    Whole-frame contrast and edges cannot establish whether text is readable.
    """

    if len(images) != len(times):
        raise ValueError("Each image requires one timestamp")
    frames, cuts = [], []
    previous = None
    for image, sec in zip(images, times):
        if sec >= 8:
            break
        if not 0 <= sec or (frames and sec <= frames[-1]["time_s"]):
            raise ValueError("Expected increasing timestamps from zero")
        rgb = image.convert("RGB")
        if previous is not None and rgb.size != previous.size:
            rgb = rgb.resize(previous.size)
        delta = 0.0
        if previous is not None:
            diff = ImageChops.difference(rgb, previous)
            delta = round(sum(ImageStat.Stat(diff).mean) / 3, 2)
        previous = rgb
        gray = rgb.convert("L")
        w, h = gray.size
        cdf = list(accumulate(gray.histogram()))
        lo = next(i for i, n in enumerate(cdf) if n * 20 >= w * h)
        hi = next(i for i, n in enumerate(cdf) if n * 20 >= 19 * w * h)
        strong = pairs = 0
        for dx, dy in ((1, 0), (0, 1)):
            if w > dx and h > dy:
                a = gray.crop((0, 0, w - dx, h - dy))
                b = gray.crop((dx, dy, w, h))
                strong += sum(ImageChops.difference(a, b).histogram()[32:])
                pairs += (w - dx) * (h - dy)
        if delta >= 35:
            cuts.append(sec)
        frames.append(dict(time_s=sec, mean_luma=round(ImageStat.Stat(gray).mean[0], 2),
                           luma_span=hi - lo, edge_pct=round(100 * strong / max(1, pairs), 2),
                           delta=delta, cut_candidate=delta >= 35))

    n = len(frames)
    bounds = [frames[0]["time_s"], *cuts, frames[-1]["time_s"]] if n else []
    gap = max((b - a for a, b in zip(bounds, bounds[1:])), default=0)
    low = sum(f["luma_span"] < 40 for f in frames)
    still = sum(f["delta"] < 3 for f in frames[1:])
    return frames, dict(samples=n, cut_candidates_s=cuts, longest_gap_s=round(gap, 3),
                        low_contrast_pct=round(100 * low / max(1, n), 1),
                        near_static_pct=round(100 * still / max(1, n - 1), 1))


def write_sheet(images: list, times: list, path: Path) -> None:
    """Show every sample in order, preserving the full picture above the timestamp."""

    count = len(images)
    if not count or count != len(times):
        raise ValueError("Expected one timestamp per image and at least one image")
    ratio = images[0].width / images[0].height
    width = max(180, min(320, round(320 * ratio)))
    height = max(96, min(320, round(width / ratio)))
    # Four quarter-second samples form one second. Keep them on the same row.
    columns = min(count, 8 if ratio < 1 and count >= 16 else 4)
    rows = (count + columns - 1) // columns
    gap, bar = 10, 34
    size = (columns * (width + gap) + gap, rows * (height + bar + gap) + gap)
    sheet = Image.new("RGB", size, "#10171e")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    for i, (frame, seconds) in enumerate(zip(images, times)):
        x = gap + i % columns * (width + gap)
        y = gap + i // columns * (height + bar + gap)
        scale = min(width / frame.width, height / frame.height)
        size = (max(1, round(frame.width * scale)), max(1, round(frame.height * scale)))
        still = frame.resize(size, Image.Resampling.LANCZOS)
        sheet.paste(still, (x + (width - still.width) // 2, y + (height - still.height) // 2))
        top = y + height
        draw.rectangle((x, top, x + width - 1, top + bar - 1), fill="#1e2b37")
        draw.rectangle((x, top, x + 3, top + bar - 1), fill="#72eac3")
        label = f"{seconds:.2f} s"
        draw.text((x + 9, top + 6), label, fill="#ffffff", font=font)
    with path.open("xb") as target:
        sheet.save(target, "JPEG", quality=91, subsampling=0)


def _review(frames, visual, audio, rest):
    cuts = visual["cut_candidates_s"]
    observations = [
        f"Резких изменений изображения — {len(cuts)}. Самый длинный отрезок "
        f"без них — {visual['longest_gap_s']:.2f} с. Проверьте склейки, движение и вспышки.",
        f"Доля кадров с низким общим контрастом — {visual['low_contrast_pct']}%. "
        "Читаемость каждой надписи нужно проверить отдельно.",
    ]
    requests = []

    def ask(frame, question):
        requests.append(dict(time_s=frame["time_s"], file=frame["file"], question=question))

    ask(frames[0], "Что зритель ожидает увидеть дальше, если смотреть без звука?")
    if len(frames) > 1:
        ask(min(frames[1:], key=lambda f: f["luma_span"]),
            "Различим ли главный объект? Если есть текст, читается ли он на телефоне?")
        if cuts:
            ask(max(frames, key=lambda f: f["delta"]),
                "Что изменилось на этом переходе? Успевает ли зритель прочитать предыдущую реплику?")
        else:
            ask(frames[-1], "Появилась ли новая информация с начала ролика? Что можно сократить?")
    onset = audio["onset_s"]
    if onset is None:
        observations.append({"no_audio": "Звуковой дорожки нет.", "unavailable": "Звук измерить не удалось.",
                             "ok": "Ни одно измеренное окно не достигло −40 dBFS."}[audio["status"]])
    else:
        observations.append(f"Первое окно со звуком от −40 dBFS начинается в {onset:.2f} с. "
                            "Это может быть голос, музыка или шум.")
        if onset < frames[0]["time_s"]:
            ask(frames[0], "Как звук до первого кадра подготавливает зрителя к изображению?")
        else:
            ask(min(frames, key=lambda f: abs(f["time_s"] - onset)),
                "Какой звук слышен первым и совпадает ли он с действием?")
    if rest:
        ask(rest[-1], "Что подтверждает обещание начала? Проверьте и финал в полном ролике.")
    return observations, sorted(requests, key=lambda r: r["time_s"])


def _notes(report):
    lines = ["# Первые секунды", "", "![Начало](opening.jpg)", ""]
    for index, name in enumerate(report["rest_sheets"], start=1):
        lines += [f"![После восьмой секунды · лист {index}]({name})", ""]
    lines.extend("- " + note for note in report["observations"])
    if report["visual"]["cut_candidates_s"]:
        changes = [f"[{f['time_s']:.2f} с]({f['file']})" for f in report["frames"] if f["cut_candidate"]]
        lines.extend(["", "Кадры с резкими изменениями", "", " · ".join(changes)])
    lines += ["", "## Проверьте на исходном видео", ""]
    for item in report["review_requests"]:
        lines.append(f"- [ ] [{item['time_s']:.2f} с]({item['file']}) — {item['question']}")
    lines += ["", "Посмотрите ролик целиком. Запишите таймкод, наблюдение и одну правку для сравнения.",
              "", "## Открыть кадр по времени", ""]
    for group in (report["frames"], report["rest_frames"]):
        for i in range(0, len(group), 4):
            links = [f"[{f['time_s']:.2f} с]({f['file']})" for f in group[i:i+4]]
            lines.append(" · ".join(links) + "  ")
        lines.append("")
    return "\n".join(lines)


def review_opening(video, out, rest_every=0):
    """Create a private output directory containing a manifest and local stills."""
    if type(rest_every) is not int or not 0 <= rest_every <= 1800:
        raise ValueError("Choose a whole number of seconds from 1 to 1800, or 0 to skip the rest")
    out = Path(out).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a new review directory")
    source = local(video)
    if source.suffix.lower() not in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
        raise ValueError("Choose a local MP4, MOV, M4V, WebM or MKV file")
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        try:
            duration, delay, has_audio = _timing(source)
            if rest_every:
                rest_every = max(rest_every, math.ceil((duration - 8) / MAX_REST))
            frames, visual, rest = _sample(source, folder, duration, delay, rest_every)
        except subprocess.TimeoutExpired:
            raise ValueError("Opening review timed out") from None
        # VFR metadata may understate the final frame time. Trust decoded pictures.
        last = (rest or frames)[-1]["time_s"]
        estimated = last >= duration
        if estimated:
            duration = last + 0.25
        opening = min(8.0, duration)
        audio = opening_audio(source, opening, has_audio)
        observations, requests = _review(frames, visual, audio, rest)
        if delay:
            observations.append(f"Изображение начинается с {delay:.3f} с. До этого кадры не отбирались.")
        if estimated:
            observations.append("Длительность в метаданных занижена. Конец ролика указан приблизительно.")
        if rest:
            observations.append(f"После восьмой секунды шаг выборки — {rest_every} с. Кадров — {len(rest)}.")
        report = dict(schema="reel-studio.opening-review.v1", duration_s=duration, opening_s=opening,
                      fps=4, sheet="opening.jpg", frames=frames, visual=visual, audio=audio,
                      video_start_s=delay, duration_estimated=estimated,
                      rest_sheets=_rest_sheets(len(rest)),
                      rest_every=rest_every, rest_frames=rest, rest_sheet="rest.jpg" if rest else None,
                      review_requests=requests, observations=observations, notes="review.md")
        (folder / "review.md").write_text(_notes(report), encoding="utf-8")
        (folder / "review.json").write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                                       allow_nan=False) + "\n", encoding="utf-8")
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
        (out / "frames").mkdir(mode=0o700)
        for path in folder.rglob("*"):
            if path.is_file():
                with path.open("rb") as src, (out / path.relative_to(folder)).open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--out", "-o", type=Path, required=True, help="Fresh directory for review files")
    parser.add_argument("--rest-every", type=int, default=0,
                        help="After 8 s, sample at least N seconds apart, up to 180 stills (default off)")
    args = parser.parse_args()
    try:
        print(json.dumps(review_opening(args.video, args.out, args.rest_every), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
