"""Bind a spoken-line review to an explicit snapshot, never to the project notes."""
import contextlib
from pathlib import Path
import tempfile


def add_arguments(parser):
    parser.add_argument("--script", type=Path, help="Local spoken.txt for this review only")
    parser.add_argument("--allow-script", action="store_true",
                        help="Also send the selected spoken lines to Google with the approved MP4")


@contextlib.contextmanager
def local_script(text):
    """Gemini's standalone reader consumes files. Do not retain extra script copies."""
    with tempfile.TemporaryDirectory(prefix="reel-spoken-") as work:
        path = Path(work)/"spoken.txt"
        path.write_text(text, encoding="utf-8")
        yield path


def approved(source, allow_script, gemini):
    """Paths come from the CLI only. The editor sends in-memory bytes, never a path."""
    if type(allow_script) is not bool or allow_script != (source is not None):
        raise ValueError("Select spoken lines and authorize them separately with --script and --allow-script")
    if source is None:
        return None
    if gemini is not True:
        raise ValueError("Script comparison also requires a confirmed video upload")
    import gemini_review
    if isinstance(source, bytes):
        if len(source) > 32768:
            raise ValueError("Сценарий должен быть не больше 32 КиБ.")
        with local_script(source.decode("utf-8-sig")) as path:
            lines = gemini_review.load_script(path)
    else:
        lines = gemini_review.load_script(source)
    return "\n".join(lines).encode("utf-8")


def compare(video, snapshot, *, review_format=None):
    import gemini_review
    options = {} if review_format is None else dict(review_format=review_format)
    if snapshot is None:
        return gemini_review.review(video, allow_upload=True, **options)
    with local_script(snapshot.decode("utf-8")) as path:
        return gemini_review.review(video, allow_upload=True, script=path, allow_script=True, **options)


def line_notes(data):
    """Use only model line numbers. Never introduce an invented cue for a missing line."""
    audio = {"matched": "Речь совпадает", "changed": "Слова изменены", "missing": "Реплика пропущена",
             "unclear": "Речь неясна", "no_track": "Нет аудио"}
    picture = {"supports": "кадр подтверждает", "contradicts": "кадр противоречит",
               "missing": "нет иллюстрации", "unclear": "неясная связь", "not_needed": "иллюстрация не нужна"}
    timing = {"on_time": "графика вовремя", "early": "графика раньше", "late": "графика позже",
              "too_short": "графика слишком короткая", "absent": "без графики", "unclear": "синхронизация неясна"}
    for row in data.get("coverage", []):
        tags = [audio[row["audio"]], picture[row["evidence"]], timing[row["graphicTiming"]]]
        if row["cognitiveLoad"] == "overloaded":
            tags.append("перегруженный кадр")
        label = f'Реплика {row["line"]} · ' + ", ".join(tags)
        details = [row[k] for k in ("heard", "visuals", "discrepancy", "suggestion") if row[k]]
        item = {"message": " · ".join([label] + details)}
        if row["start"] is not None:
            item.update(start=row["start"], end=row["end"])
        yield item
