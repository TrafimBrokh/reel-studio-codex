"""Make a local picture contact sheet and a human review worksheet from the final cut."""
import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

from animate import FONTS
from project import media_info
from reel import FF, local

_INPUT = ["-threads", "2", "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm"]
_LIMIT = 240000


def _timestamps(path):
    # Decode in presentation order. The last image and irregular frame intervals
    # cannot reliably be recovered from duration * nominal fps.
    cmd = ["ffprobe", "-v", "error", *_INPUT, "-select_streams", "V:0",
           "-read_intervals", f"%+#{_LIMIT+1}", "-show_entries",
           "frame=best_effort_timestamp_time:frame_side_data=", "-of", "csv=p=0", str(path)]
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    if result.returncode or result.stderr:
        raise ValueError("Cannot read the frame timestamps")
    pts = [float(line.split(b",", 1)[0]) for line in result.stdout.splitlines() if line.strip()]
    if not pts or len(pts) > _LIMIT or not all(map(math.isfinite, pts)):
        raise ValueError("Choose a video with 1 to 240000 timestamped frames")
    if any(b <= a for a, b in zip(pts, pts[1:])):
        raise ValueError("Frame times must be increasing")
    return [round(t-pts[0], 6) for t in pts]


def _select(times, count, hotspots):
    """Keep first and last, requested moments and more detail at the start."""
    last = len(times)-1
    count = min(count, len(times))
    opening = min(4., times[-1]*.4)
    focus = {bisect_right(times, t)-1 for t in hotspots}
    chosen = {0, last} | focus
    available = count-len(chosen)
    early = math.ceil(available*.4)
    rest = available-early
    targets = [opening*i/early for i in range(1, early+1)]
    targets.extend(opening+(times[-1]-opening)*i/(rest+1) for i in range(1, rest+1))
    chosen.update(bisect_right(times, t)-1 for t in targets)
    # A low frame rate or a requested moment can consume an existing sample.
    while len(chosen) < count:
        ordered = sorted(chosen)
        a, b = max(zip(ordered, ordered[1:]), key=lambda pair: pair[1]-pair[0])
        chosen.add((a+b)//2)
    result = []
    for i, index in enumerate(sorted(chosen), 1):
        role = "ending" if index == last and last else "opening" if times[index] <= opening else "body"
        result.append(dict(file=f"frame-{i:02}.jpg", seconds=times[index], index=index,
                           role=role, focus=index in focus))
    return result


def _extract(path, meta, frames, dest):
    width, height = meta["width"], meta["height"]
    scale = min(1., 1200/max(width, height))
    w, h = max(1, round(width*scale)), max(1, round(height*scale))
    pick = "+".join(f"eq(n,{frame['index']})" for frame in frames)
    vf = f"select='{pick}',scale={w}:{h},setsar=1"
    result = subprocess.run(FF + ["-xerror", "-filter_threads", "1", *_INPUT,
                            "-i", str(path), "-map", "0:V:0", "-an", "-map_metadata", "-1",
                            "-vf", vf, "-vsync", "0", "-frames:v", str(len(frames)),
                            "-q:v", "2", "-pix_fmt", "yuvj444p", "frame-%02d.jpg"],
                            cwd=dest, capture_output=True, timeout=300)
    if result.returncode or not all((dest/f["file"]).is_file() for f in frames):
        raise ValueError("Could not extract all review frames")


def _stamp(t):
    m, ms = divmod(round(t*1000), 60000)
    return f"{m:02}:{ms//1000:02}.{ms%1000:03}"


def _sheet(folder, report):
    frames = report["frames"]
    portrait = report["height"] > report["width"]
    columns = min(len(frames), 4 if portrait else 3)
    width = 300 if portrait else 432
    height = max(100, min(470, round(width*report["height"]/report["width"])))
    gap, head, bar = 16, 68, 38
    rows = math.ceil(len(frames)/columns)
    sheet = Image.new("RGB", (columns*(width+gap)+gap, head+rows*(height+bar+gap)), "#10171e")
    draw = ImageDraw.Draw(sheet)
    face = next((f for f in FONTS if Path(f).is_file()), None)
    font = ImageFont.truetype(face, 17) if face else ImageFont.load_default()
    accent = "#72eac3"
    draw.text((gap, 23), "REEL STUDIO   /   FRAMES", font=font, fill=accent)
    if columns > 1:
        title = f"{len(frames)} stills    /    {_stamp(report['duration'])}"
        draw.text((sheet.width-gap-draw.textlength(title, font=font), 23), title, font=font, fill="white")
    for i, frame in enumerate(frames):
        x, y = gap+i%columns*(width+gap), head+i//columns*(height+bar+gap)
        draw.rectangle((x, y, x+width-1, y+height-1), fill="#070b0f")
        with Image.open(folder/frame["file"]) as image:
            image.thumbnail((width, height), Image.Resampling.LANCZOS)
            sheet.paste(image, (x+(width-image.width)//2, y+(height-image.height)//2))
        draw.text((x, y+height+9), f"{i+1:02}    {_stamp(frame['seconds'])}", font=font, fill="white")
        label = "FOCUS" if frame["focus"] else frame["role"].upper()
        draw.text((x+width-draw.textlength(label, font=font), y+height+9), label,
                  font=font, fill="#ffd17a" if frame["focus"] else accent)
    sheet.save(folder/report["sheet"], quality=91, subsampling=0)


def _notes(report):
    rows = ["# Просмотр монтажа", "",
            "Это выборка кадров. Откройте оригинал и просмотрите ролик целиком перед правками.", "",
            f"![Кадры в порядке воспроизведения]({report['sheet']})", "",
            "## Кадры для проверки", "",
            "| Кадр | Время | Часть | Что видно | Предложение |",
            "|---|---|---|---|---|"]
    roles = dict(opening="Начало", body="Середина", ending="Финал")
    for i, frame in enumerate(report["frames"], 1):
        detail = roles[frame["role"]] + (" · отметка" if frame["focus"] else "")
        rows.append(f"| [{i:02}]({frame['file']}) | {_stamp(frame['seconds'])} | {detail} | | |")
    rows.extend(["", "- [ ] Понятно ли по первым кадрам, что зритель увидит дальше?",
                 "- [ ] Можно ли прочесть надписи до смены плана?",
                 "- [ ] Виден ли в конце обещанный результат?", ""])
    if report["hasAudio"]:
        rows.extend(["## Прослушивание оригинала", "",
                     "Звуковая дорожка есть. Содержимое звука здесь не анализировалось.", ""])
        for cue in report["listening"]:
            rows.append(f"- [ ] {_stamp(cue['start'])}–{_stamp(cue['end'])} — {cue['prompt']}")
    else:
        rows.append("Звуковой дорожки нет. Проверьте, достаточно ли изображения для понимания истории.")
    rows.extend(["", "## Решение после просмотра", "",
                 "Запишите таймкод, наблюдение и проверяемую правку. Отделяйте факты от догадок.",
                 "После согласования сравните исправленный экспорт с исходным.", ""])
    return "\n".join(rows)


def _listening(duration, hotspots):
    windows = [(0., min(duration, 4.), "Соответствуют ли первые слова тому, что появляется в кадре?"),
               (max(0., duration/2-1.5), min(duration, duration/2+1.5),
                "Сохраняется ли смысл речи на склейках? Хорошо ли слышен голос?"),
               (max(0., duration-3.), duration, "Слышно ли окончание фразы или звука до конца ролика?")]
    for t in sorted(set(hotspots)):
        windows.append((max(0., t-1.), min(duration, t+1.), "Сверьте звук и действие у отмеченного момента."))
    return [dict(start=round(a, 6), end=round(b, 6), prompt=q) for a, b, q in sorted(windows)]


def create(video, out, *, count=12, hotspots=()):
    """Write a private worksheet, contact sheet and individual JPEGs. No model or upload."""
    if type(count) is not int or not 4 <= count <= 24:
        raise ValueError("Choose 4 to 24 samples")
    if not isinstance(hotspots, (tuple, list)) or len(hotspots) > min(6, count-3):
        raise ValueError("Use up to six focus times and reserve three samples")
    out = Path(out).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a new review directory")
    path = local(video)
    if path.suffix.lower() not in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
        raise ValueError("Choose a local MP4, MOV, M4V, WebM or MKV file")
    meta = media_info(path)
    duration = meta["duration"]
    if (meta["kind"] != "video" or not .001 <= duration <= 1800 or
            not all(1 <= meta[k] <= 8192 for k in ("width", "height"))):
        raise ValueError("Choose a video up to 30 minutes and 8192 pixels per side")
    if any(type(t) not in (int, float) or not 0 <= t < duration for t in hotspots):
        raise ValueError("Each focus time must be inside the video")
    try:
        times = _timestamps(path)
        frames = _select(times, count, hotspots)
        report = dict(duration=duration, width=meta["width"], height=meta["height"],
                      hasAudio=meta["audio"], sheet="contact-sheet.jpg", notes="review.md",
                      frames=frames, listening=_listening(duration, hotspots) if meta["audio"] else [])
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            _extract(path, meta, frames, folder)
            _sheet(folder, report)
            (folder/report["notes"]).write_text(_notes(report), encoding="utf-8")
            (folder/"frames.json").write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                                         allow_nan=False)+"\n", encoding="utf-8")
            out.mkdir(mode=0o700, parents=True, exist_ok=False)
            for item in folder.iterdir():
                with (out/item.name).open("xb") as stream:
                    stream.write(item.read_bytes())
        return report
    except subprocess.TimeoutExpired:
        raise ValueError("Video decoding timed out") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--out", "-o", type=Path, required=True, help="New directory for all review files")
    parser.add_argument("--count", type=int, default=12, help="4–24 stills, including marked moments")
    parser.add_argument("--at", type=float, action="append", default=[], help="Focus time in seconds, repeatable")
    args = parser.parse_args()
    try:
        data = create(args.video, args.out, count=args.count, hotspots=args.at)
        print(json.dumps(dict(sheet=data["sheet"], notes=data["notes"], frames=len(data["frames"]),
                              hasAudio=data["hasAudio"])))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
