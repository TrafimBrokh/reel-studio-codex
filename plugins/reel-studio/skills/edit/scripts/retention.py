"""Inspect observed retention for one edit from local CSV or saved YouTube Analytics."""
import argparse
from bisect import bisect_left
import csv
import io
import json
import math
import os
from pathlib import Path
import re


MAX_BYTES = 2 * 1024**2
MAX_ROWS = 10000
TIME = {
    "seconds": {"time", "second", "seconds", "s", "times", "timeseconds", "timestamp",
                "время", "секунда", "секунды", "секунд", "времяс", "времясек", "времясекунды"},
    "percent": {"time%", "timepercent", "elapsedtime%", "elapsedvideotime%", "videoposition%",
                "position%", "positionpercent", "timeline%", "video%", "процентвидео", "позиция%",
                "время%", "прогресс%", "долявидео%"},
    "ratio": {"elapsedvideotimeratio", "timeratio", "positionratio"},
}
AUDIENCE = {
    "percent": {"retention", "retention%", "retentionpercent", "audienceretention", "audienceretention%",
                "audienceretentionpercent", "percent", "audience%", "viewers%", "удержание",
                "удержание%", "удержаниеаудитории", "удержаниеаудитории%", "зрители%"},
    "ratio": {"audiencewatchratio", "retentionratio"},
}


def _column(header, aliases):
    matches = [(index, unit) for index, key in enumerate(header)
               for unit, names in aliases.items() if key in names]
    if len(matches) != 1:
        raise ValueError("Нужны однозначные колонки времени и удержания, например seconds,retention_percent")
    return matches[0]


def _number(cell, unit, line):
    value = cell.strip().replace(",", ".")
    if unit == "percent" and value.endswith("%"):
        value = value[:-1].rstrip()
    if unit == "seconds" and ":" in value:
        if re.fullmatch(r"(?:[0-9]{1,6}:)?[0-9]{1,2}:[0-5][0-9](?:\.[0-9]+)?", value):
            fields = value.split(":")
            if len(fields) == 2 or int(fields[-2]) < 60:
                return sum(float(part) * 60**i for i, part in enumerate(reversed(fields)))
    elif re.fullmatch(r"(?:[0-9]{1,16}(?:\.[0-9]{1,20})?|\.[0-9]{1,20})", value):
        return float(value)
    raise ValueError(f"Строка {line}. Проверьте числа, единицы и пропуски.")


def _csv(text, duration):
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES or "\x00" in text:
        raise ValueError("Укажите текст CSV в UTF-8 размером до 2 МиБ.")
    text = text.lstrip("\ufeff \r\n")
    first = text.splitlines()[0] if text else ""
    # Only the header determines the separator. Decimal commas may occur in data.
    for delimiter in (";", "\t", ","):
        if delimiter in first:
            break
    else:
        raise ValueError("Укажите заголовок и строки CSV с разделителем запятая, точка с запятой или табуляция.")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        header = [re.sub(r"[\s_()\-\.]", "", col.casefold()) for col in next(reader)]
        ti, tunit = _column(header, TIME)
        vi, vunit = _column(header, AUDIENCE)
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(f"Строка {reader.line_num}. Число столбцов отличается от заголовка.")
            t = _number(row[ti], tunit, reader.line_num)
            v = _number(row[vi], vunit, reader.line_num)
            if tunit == "percent":
                t /= 100
            if tunit != "seconds":
                if t > 1:
                    raise ValueError("Позиция выходит за границы ролика.")
                t *= duration
            yield t, v * 100 if vunit == "ratio" else v
    except csv.Error as exc:
        raise ValueError("Некорректный CSV. Проверьте кавычки и длину полей.") from exc


def _valid(number):
    return type(number) in (float, int) and 0 <= number <= 1e9 and math.isfinite(number)


def _youtube(data, video_id, duration):
    """Reuse only observed ratios from a saved youtube_stats.py report."""
    videos = data.get("videos") if isinstance(data, dict) else None
    if not isinstance(videos, list):
        raise ValueError("Ожидался отчёт youtube_stats.py.")
    selected = [v for v in videos if isinstance(v, dict) and v.get("videoId") == video_id]
    if len(selected) != 1 or not video_id:
        raise ValueError("Выберите одно видео по его ID.")
    stats = selected[0].get("analytics")
    curve = stats.get("retention") if isinstance(stats, dict) else None
    if not isinstance(curve, list):
        raise ValueError("Для этого видео нет измерений удержания.")
    for row in curve:
        if not isinstance(row, dict):
            raise ValueError("Нужны числовые измерения удержания.")
        t, v = row.get("elapsedVideoTimeRatio"), row.get("audienceWatchRatio")
        if not _valid(t) or t > 1 or not _valid(v):
            raise ValueError("В измерениях удержания пропущены или неверно указаны доли.")
        yield t * duration, v * 100


def _segments(segments, times, points, duration):
    if segments is None:
        return []
    if not isinstance(segments, list) or not 1 <= len(segments) <= MAX_ROWS:
        raise ValueError("Укажите список отрезков режиссёрского отчёта.")
    windows = []
    prev = 0
    for i, segment in enumerate(segments):
        a, b = (segment.get("start"), segment.get("end")) if isinstance(segment, dict) else (None, None)
        if not (_valid(a) and _valid(b) and prev <= a < b <= duration):
            raise ValueError("Проверьте границы и порядок отрезков режиссёрского отчёта.")
        left = bisect_left(times, a)
        right = len(times) if b == duration else bisect_left(times, b)
        window = dict(index=i, start=a, end=b, samples=right-left)
        if right > left:
            window.update(firstPercent=points[left]["percent"], lastPercent=points[right-1]["percent"])
        windows.append(window)
        prev = b
    return windows


def _report(rows, duration, segments, source):
    if not _valid(duration) or duration <= 0:
        raise ValueError("Укажите длительность видео в секундах.")
    points, warnings = [], []
    for seconds, percent in rows:
        if len(points) >= MAX_ROWS:
            raise ValueError("Используйте до 10 000 измерений.")
        if not 0 <= seconds <= duration or not _valid(percent):
            raise ValueError("Значения вне допустимых границ. Проверьте единицы и длительность.")
        points.append(dict(time=round(seconds, 9), percent=round(percent, 9)))
    if len(points) < 2:
        raise ValueError("Для сравнения нужны хотя бы два измерения.")
    points.sort(key=lambda p: p["time"])
    times = [p["time"] for p in points]
    if len(set(times)) != len(times):
        raise ValueError("Укажите только одно измерение для каждой позиции.")
    if len(points) < 5 or any(b-a > duration*.2 for a, b in zip(times, times[1:])):
        warnings.append("Редкие измерения. Момент изменения внутри интервала неизвестен.")
    if times[0] > duration*.05 or times[-1] < duration*.95:
        warnings.append("Измерения охватывают только часть видео.")
    windows = _segments(segments, times, points, duration)

    drops = []
    for a, b in zip(points, points[1:]):
        if a["percent"] > b["percent"]:
            delta = round(a["percent"] - b["percent"], 9)
            drops.append(dict(start=a["time"], end=b["time"], fromPercent=a["percent"],
                              toPercent=b["percent"], delta=delta,
                              message=f"Удержание снизилось на {delta:g} п. п. между замерами."))
    drops = sorted(drops, key=lambda x: -x["delta"])[:10]
    for event in drops:
        event["segmentIndexes"] = [s["index"] for s in windows
                                   if s["end"] > event["start"] and s["start"] < event["end"]]

    # Collapse a plateau to its first observation. Extremes need both neighbours.
    runs = []
    for p in points:
        if not runs or runs[-1]["percent"] != p["percent"]:
            runs.append(p)
    peaks = []
    for left, p, right in zip(runs, runs[1:], runs[2:]):
        if left["percent"] < p["percent"] > right["percent"]:
            peaks.append(dict(p, message=f"Локальный пик удержания {p['percent']:g}%."))
    peaks = sorted(peaks, key=lambda x: -x["percent"])[:10]
    for event in peaks:
        event["segmentIndexes"] = [s["index"] for s in windows if s["start"] <= event["time"] < s["end"]]

    summary = dict(samples=len(points), firstPercent=points[0]["percent"], lastPercent=points[-1]["percent"],
                   maxPercent=max(p["percent"] for p in points), largestDrop=drops[0]["delta"] if drops else 0,
                   coverageStart=times[0], coverageEnd=times[-1])
    return dict(duration=duration, source=source, points=points, drops=drops, peaks=peaks,
                summary=summary, segments=windows, warnings=warnings)


def analyze(csv_text, duration, *, segments=None):
    """Read observations only. Never convert predicted attention into audience data."""
    return _report(_csv(csv_text, duration), duration, segments, "csv")


def _read(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Размер файла превышает 2 МиБ.")
    return raw.decode("utf-8-sig")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("input", type=Path, help="Local CSV, or a saved analytics report with --video-id")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--duration", type=float, help="Length of this cut in seconds")
    source.add_argument("--director", type=Path, help="Local film_director.py JSON for this exact cut")
    parser.add_argument("--video-id", help="Select one video from a youtube_stats.py Analytics JSON file")
    parser.add_argument("--out", type=Path, help="Fresh private JSON filename, defaults to stdout")
    args = parser.parse_args(argv)
    try:
        duration, segments = args.duration, None
        if args.director:
            film = json.loads(_read(args.director))
            if not isinstance(film, dict) or not isinstance(film.get("segments"), list):
                raise ValueError("Укажите отчёт film_director.py.")
            duration, segments = film.get("duration"), film["segments"]
        text = _read(args.input)
        if args.video_id is None:
            report = analyze(text, duration, segments=segments)
        else:
            report = _report(_youtube(json.loads(text), args.video_id, duration), duration, segments, "youtube")
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with open(args.out, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
                json.dump(report, stream, indent=2, ensure_ascii=False, allow_nan=False)
                stream.write("\n")
        else:
            print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
