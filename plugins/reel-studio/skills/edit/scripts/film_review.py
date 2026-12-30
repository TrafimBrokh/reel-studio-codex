"""Review an export locally. Whole-video analysis by Google requires --gemini-upload."""
import argparse
import base64
from html import escape
import json
from pathlib import Path
import subprocess
import sys

import gemini_format
import review_script


def _file(value):
    path = Path(value).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Expected a local file")
    return path


def review(video, out, *, project=None, model=None, csv_text=None, faces=True,
           fix=False, locked=(), progress=None, gemini=False, frames=False,
           opening=False, script=None, allow_script=False, review_format=None):
    """Run core checks, then independently requested modules. Never edit inputs."""
    import visual_qa
    import film_director

    if any(type(flag) is not bool for flag in (gemini, frames, opening)):
        raise ValueError("Choose review modes with explicit boolean flags")
    profile = gemini_format.checklist(review_format) if review_format is not None else None
    if gemini and Path(video).expanduser().is_symlink():
        raise ValueError("Select the original local MP4 for a Gemini review")
    script_snapshot = review_script.approved(script, allow_script, gemini)
    video = _file(video)
    if project is not None:
        project = _file(project)
    if fix and project is None:
        raise ValueError("Automatic repair requires the matching project file")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise ValueError("Select an installed local model or omit --model")
    out = Path(out).expanduser().absolute()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = dict(quality=None, director=None, faces=None, vision=None,
                  retention=None, repair=None, gemini=None, frames=None, opening=None, warnings=[])
    if profile is not None:
        report["reviewProfile"] = profile

    def stage(key):
        if progress is not None:
            progress(key)

    def optional(key, run, warning):
        stage(key)
        try:
            report[key] = run()
        except (ValueError, RuntimeError, OSError, ImportError, subprocess.SubprocessError):
            # Tool errors can include file paths, CSV values or model output.
            report["warnings"].append(warning)

    stage("quality")
    qa = report["quality"] = visual_qa.analyze(video, project, out=out/"quality")
    stage("director")
    director = report["director"] = film_director.analyze(video, project)

    def scan_faces():
        import face_review
        return face_review.analyze(video, project)

    def critique():
        import film_vision
        return film_vision.critique(video, model)

    def whole_film():
        if profile is not None:
            return review_script.compare(video, script_snapshot, review_format=profile["format"])
        return review_script.compare(video, script_snapshot)

    def opening_guide():
        from opening_review import review_opening
        return review_opening(video, out/"opening", rest_every=1)

    def picture_guide():
        import producer_frames
        return producer_frames.create(video, out/"frames")

    def measured():
        import retention
        return retention.analyze(csv_text, director["duration"], segments=director["segments"])

    def repair():
        import visual_repair
        # The model can give notes. Only deterministic checks can request edits.
        observed = report["faces"] or {}
        evidence = dict(qa, issues=qa["issues"] + observed.get("issues", []))
        return visual_repair.repair(video, project, out/"repair", report=evidence, locked=locked)

    if director.get("projectMatchesDuration") is False:
        report["warnings"].append("Хронометраж проекта отличается. Проверьте, что видео соответствует проекту.")
    if faces:
        if sys.platform == "darwin":
            optional("faces", scan_faces, "Проверка лиц не завершилась. Проверьте доступность Swift и Apple Vision.")
        else:
            report["warnings"].append("Поиск лиц через Apple Vision доступен на macOS.")
    if model is not None:
        optional("vision", critique, "Нет разбора от модели. Проверьте локальный сервер Ollama и поддержку изображений.")
    if gemini:
        # Consent covers only this render, never a repair copy or a retry.
        optional("gemini", whole_film, "Gemini не вернул разбор. Проверьте ключ Gemini, доступ к модели "
                 "и формат MP4. Если началась загрузка, проверьте удаление файла в Google.")
        verdict = report["gemini"]
        if verdict and not verdict.get("deleted"):
            report["warnings"].append("Google не подтвердил удаление загруженного файла. Проверьте список файлов Gemini.")
    if frames or (gemini and not report["gemini"]):
        optional("frames", picture_guide, "Не удалось создать подборку кадров для ручного просмотра.")
    if opening:
        optional("opening", opening_guide, "Не удалось проверить начало. Просмотрите первые восемь секунд вручную.")
    if csv_text is not None:
        optional("retention", measured, "CSV не принят. Проверьте заголовки, единицы измерения и длительность ролика.")
    if fix:
        optional("repair", repair, "Исправленное видео не получено. Проверьте проект, параметры экспорта и рендерер.")

    stage("report")
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
    page = _html(report, out)
    for name, body in (("review.json", payload), ("review.html", page)):
        with (out/name).open("x", encoding="utf-8") as file:
            file.write(body + "\n")
    stage("done")
    return report


def _stamp(seconds):
    minutes, ms = divmod(round(seconds*1000), 60000)
    return f"{minutes:02d}:{ms//1000:02d}.{ms%1000:03d}"


def _range(row):
    start = _stamp(row["start"])
    end = _stamp(row["end"])
    return start if start == end else f"{start}–{end}"


def _chart(duration, series, label, ceiling=100, unit=""):
    """Draw timestamped points without extending partial data to the full runtime."""
    w, h = 864, 150
    svg = [f'<svg viewBox="0 0 960 198" role="img" aria-label="{escape(label)}">']
    for value in (0, ceiling/2, ceiling):
        y = 16+h*(1-value/ceiling)
        svg.append(f'<path d="M56 {y}h{w}" stroke="#dfe7ea"/>'
                   f'<text x="50" y="{y+4}" text-anchor="end">{value:g}{unit}</text>')
    for i in range(5):
        x = 56+w*i/4
        svg.append(f'<text x="{x}" y="190" text-anchor="middle">{duration*i/4:.2f} с</text>')
    for points, color in series:
        coords = [(56+w*t/duration, 16+h*(1-v/ceiling)) for t, v in points]
        if len(coords) == 1:
            x, y = coords[0]
            svg.append(f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>')
        elif coords:
            line = " ".join(f"{x:.2f},{y:.2f}" for x, y in coords)
            svg.append(f'<polyline points="{line}" fill="none" stroke="{color}" '
                       'stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>')
    svg.append("</svg>")
    return '<div class="plot">'+"".join(svg)+"</div>"


def _thumbnail(folder, name, budget):
    # Only the local QA engine creates evidence images. Never fetch model URLs.
    if (folder is None or not isinstance(name, str) or Path(name).name != name
            or not name.lower().endswith((".jpg", ".jpeg"))):
        return ""
    path = folder/name
    try:
        if (folder.is_symlink() or path.is_symlink() or not path.is_file()
                or path.stat().st_size > min(512*1024, budget[0])):
            return ""
        data = path.read_bytes()
    except OSError:
        return ""
    if not data.startswith(b"\xff\xd8\xff"):
        return ""
    budget[0] -= len(data)
    image = base64.b64encode(data).decode("ascii")
    return f'<img loading="lazy" src="data:image/jpeg;base64,{image}" alt="Проверяемый кадр">'


def _notes(rows, folder=None, budget=None):
    labels = {"warning": "Внимание", "error": "Ошибка", "info": "Наблюдение"}
    items = []
    for row in rows:
        meta = []
        if "start" in row and "end" in row:
            meta.append(_range(row))
        elif "start" in row:
            meta.append(_stamp(row["start"]))
        elif "time" in row:
            meta.append(_stamp(row["time"]))
        severity = row.get("severity")
        if severity in labels:
            meta.append(labels[severity])
        tag = f'<b class="alert">{" · ".join(meta)}</b>' if meta else ""
        image = _thumbnail(folder, row.get("image"), budget)
        items.append(f'<li>{image}<div>{tag}<p>{escape(row["message"])}</p></div></li>')
    return '<ul>'+"".join(items)+"</ul>" if items else ""


def _direction(data, duration):
    s, parts = data["summary"], data["segments"]
    facts = "".join(f'<div><b>{label}</b><p>{escape(s[key])}</p></div>' for label, key in (
        ("Начало", "hook"), ("Ритм", "pace"), ("Композиция", "focus"), ("Развитие", "arc")) if s.get(key))
    rows = "".join(
        f'<tr><td>{_range(part)}</td><td>{part["attention"]:.0f}</td><td>{part["energy"]:.0f}</td>'
        f'<td>{escape(part["emotion"])}</td><td>{escape(part["composition"])}</td></tr>'
        for part in parts)
    series = []
    for key, color in (("attention", "#006755"), ("energy", "#bf511e")):
        points = [(p[edge], p[key]) for p in parts for edge in ("start", "end")]
        series.append((points, color))
    return f"""
    <section><h2>Режиссёрский разбор</h2><div class="facts">{facts}</div>
    <h3><span class="mint">● Внимание</span> &nbsp; <span class="orange">● Энергия</span></h3>
    <p>Оценки по признакам монтажа от 0 до 100. Эмоциональный тон описывает сцену.
    Реакцию аудитории можно проверить по данным просмотров.</p>
    {_chart(duration, series, "Внимание и энергия по фрагментам")}
    {_notes(data["recommendations"])}
    <details><summary>Все фрагменты · {len(parts)}</summary>
    <div class="table"><table><thead><tr><th>Таймкод</th><th>Внимание</th><th>Энергия</th>
    <th>Тон</th><th>Композиция</th></tr></thead><tbody>{rows}</tbody></table></div></details></section>"""


def _audience(data, duration):
    if not data:
        return ""
    points = [(p["time"], p["percent"]) for p in data["points"]]
    series = [(points, "#355fc1")]
    ceiling = max(100, max(p for _, p in points))
    metrics = data["summary"]
    warnings = "".join(f"<p>{escape(note)}</p>" for note in data.get("warnings", []))
    return f"""
    <section><h2>Удержание по данным CSV</h2>
    <p>Точек в файле · {len(points)}. Первый замер · {metrics["firstPercent"]:.1f}%.
    Последний · {metrics["lastPercent"]:.1f}%. Значения выше 100% возможны при повторных просмотрах.</p>
    {_chart(duration, series, "Удержание зрителей по импорту", ceiling, "%")}{warnings}
    {_notes(data["drops"])}{_notes(data["peaks"])}</section>"""


def _vision(data):
    if not data:
        return ""
    rows = []
    for beat in data["beats"]:
        rows.append(dict(start=beat["start"], end=beat["end"],
                         message=" · ".join(beat[k] for k in ("emotion", "composition", "suggestion"))))
    return f"""
    <section><h2>Заметки локальной модели</h2><p>{escape(data["summary"])}</p>
    <p>Оценка отдельных кадров. Эти подсказки не меняют монтаж.</p>
    {_notes(data["issues"])}
    <details><summary>По кадрам · {len(rows)}</summary>{_notes(rows)}</details></section>"""


def _review_plan(profile):
    if not profile:
        return ""
    items = "".join(f"<li>{escape(item)}</li>" for item in profile["checklist"])
    return (f'<section><h2>План проверки · {escape(profile["format"])}</h2>'
            '<p>Проверяйте только применимые пункты. Для замечаний отмечайте таймкоды. '
            'Если нет звуковой дорожки, пропустите проверку звука.</p>'
            f'<ul lang="en">{items}</ul></section>')


def _gemini(data):
    if not data:
        return ""
    priority = {"high": "В первую очередь", "medium": "Проверить", "low": "По желанию"}
    info = "со звуком" if data.get("hasAudio") else "без звуковой дорожки"
    rows = []
    for item in data["notes"]:
        label = priority.get(item["priority"], "Проверить")
        rows.append(dict(start=item["start"], end=item["end"],
                         message=f'{label} · {item["issue"]} {item["suggestion"]}'))
    coverage = list(review_script.line_notes(data))
    script = ("<h3>Сопоставление реплик и кадров</h3>" + _notes(coverage)) if coverage else ""
    return (f'<section><h2>Разбор всего ролика · Gemini</h2><p>{escape(data["summary"])}</p>'
            f'<p>Исходный экспорт {info}. Модель {escape(data["model"])}. '
            'Сверьте каждую рекомендацию с видео. Автоправки по ним не выполнялись.</p>'
            + _notes(rows) + script + '</section>')


def _sheet(folder, filename):
    path = folder/filename
    sheet = ""
    if (not folder.is_symlink() and not path.is_symlink() and path.is_file()
            and path.stat().st_size <= 4*1024*1024):
        raw = path.read_bytes()
        if raw.startswith(b"\xff\xd8\xff"):
            image = base64.b64encode(raw).decode("ascii")
            sheet = f'<img class="sheet" alt="Кадры с таймкодами" src="data:image/jpeg;base64,{image}">'
    return sheet


def _opening(data, folder):
    if not data:
        return ""
    summary = f'Кадров в выборке — {len(data["frames"])}. Первые {data["opening_s"]:.2f} с, 4 кадра в секунду.'
    notes = "".join(f"<p>{escape(item)}</p>" for item in data["observations"])
    questions = [dict(start=r["time_s"], message=r["question"]) for r in data["review_requests"]]
    pages = "".join(_sheet(folder, name) for name in data.get("rest_sheets", []))
    tail = ('<details><summary>От восьмой секунды до финала</summary>' + pages + '</details>') if pages else ""
    return ('<section><h2>Первые секунды</h2>' + f'<p>{summary}</p>' + notes +
            _sheet(folder, "opening.jpg") + tail + _notes(questions) + '</section>')


def _frames(data, folder):
    if not data:
        return ""
    sheet = _sheet(folder, "contact-sheet.jpg")
    return ('<section><h2>Просмотр по кадрам</h2>'
            '<p>Сверьте начало, смены планов и финал с исходным видео. '
            'Для проверки речи и звука включите сам ролик. Лист проверки находится в frames/review.md.</p>'
            + sheet + '</section>')


def _checks(qa, faces, folder, budget):
    meta = qa["summary"]
    title = f'Проверено кадров · {qa["samples"]}. Замечаний по видео и монтажу · {meta["total"]}.'
    if meta["truncated"]:
        title += f' Показано замечаний · {len(qa["issues"])}.'
    if not qa.get("project"):
        title += " Для проверки слоёв титров добавьте исходный проект."
    body = f'<p>{title}</p>' + _notes(qa["issues"], folder, budget)
    if faces is not None:
        body += f'<h3>Лица и границы кадра · {len(faces["issues"])}</h3>'
        counts = faces.get("summary", {})
        if "samples" in counts and "framesWithFaces" in counts:
            body += (f'<p>Проверено кадров · {counts["samples"]}. '
                     f'Лица обнаружены в {counts["framesWithFaces"]}.</p>')
        if counts.get("truncated"):
            body += "<p>Перечень замечаний сокращён.</p>"
        body += _notes(faces["issues"])
    return body


def _repairs(data, folder, budget):
    if not data:
        return ""
    result = ('Создана отдельная версия. Сравните её с оригиналом и проверьте оставшиеся замечания.'
              if data["video"] else 'Безопасных изменений нет. Дополнительный рендер не понадобился.')
    body = f'<section><h2>Автоисправление</h2><p>{result}</p>'
    if data["changes"]:
        body += "<h3>Применено в копии</h3>" + _notes(data["changes"])
    if data["skipped"]:
        body += "<h3>Для ручной правки</h3>" + _notes(data["skipped"])
    if data["after"]:
        body += "<h3>Повторная проверка</h3>"
        body += _checks(data["after"], data.get("afterFaces"), folder/"after", budget)
    return body + "</section>"


_STYLE = """
*{box-sizing:border-box}
:root{font:16px/1.53 system-ui,sans-serif;color:#142930;background:#edf2f2}
body{margin:0;overflow-wrap:anywhere}
main{max-width:67rem;margin:auto;padding:1.5rem 1rem 3rem}
header,section,aside{border-radius:1.4rem;padding:clamp(1.2rem,4vw,2.4rem)}
header{background:#102932;color:#fff;border-top:6px solid #6be4bd}
section,aside{margin-top:1rem;background:#fff}
aside{background:#fff0d3;color:#713d12}
h1,h2,h3,p,ul{margin:0}
h1,h2{line-height:1.14;letter-spacing:-.04em}
h1{font-size:clamp(2rem,6vw,4.2rem);margin:.65rem 0 1rem}
h2{font-size:clamp(1.45rem,4.5vw,2.2rem);margin-bottom:1rem}
h3{font-size:1.03rem;margin:1.5rem 0 .4rem}
p+p{margin-top:.4rem}
header b,header small{color:#8fefd1;letter-spacing:.08em;text-transform:uppercase}
header p,.alert,td:nth-child(-n+3){font-variant-numeric:tabular-nums}
header p{font-size:1.05rem}
nav{display:flex;flex-wrap:wrap;gap:.45rem;margin-top:1.45rem}
a{color:inherit;text-decoration:none;border:1px solid #78abac;border-radius:2rem;padding:.4rem .8rem}
a:hover,a:focus-visible{background:#d6fff2;color:#102932}
section:target{outline:2px solid #0b8964}
.facts{display:grid;grid-template-columns:1fr 1fr;gap:1.2rem}
.facts b,.mint{color:#006755}
.orange{color:#ad461a}
.table,.plot{overflow-x:auto;margin-top:1rem}
svg{display:block;width:100%;min-width:31rem}
text{font:13px system-ui;fill:#445864}
ul{list-style:none;padding:0}
li{display:flex;align-items:center;gap:1rem;border-top:1px solid #dae7e5;padding:.9rem 0;break-inside:avoid}
li:first-child{margin-top:1rem}
img{max-width:22%;max-height:8.5rem;border-radius:.5rem}
img.sheet{max-width:100%;max-height:none;display:block;margin:1rem auto 0}
.alert{color:#085951;font-size:.84rem}
table{width:100%;border-collapse:collapse;font-size:.93rem}
td,th{padding:.75rem;text-align:left;border-bottom:1px solid #dfe7ea;vertical-align:top}
td:first-child{white-space:nowrap}
summary{font-weight:650;cursor:pointer;color:#006755;margin-top:1rem}
footer{padding:1.5rem .3rem;color:#425a60;font-size:.9rem}
@media(max-width:640px){.facts{grid-template-columns:1fr}main{padding:.75rem}li{gap:.65rem}img{max-width:28%}}
@media print{body,:root{background:white;color:black;font-size:10pt}main{padding:0}
 header,section,aside{background:white;color:black;padding:.5rem 0}header b{color:#006755}nav{display:none}
 h1{font-size:22pt}h2{font-size:17pt}h2,h3,summary{break-after:avoid}.plot{break-inside:avoid}}
"""


def _html(report, out):
    qa, director = report["quality"], report["director"]
    duration = qa["duration"]
    budget = [6*1024*1024]
    notices = "".join(f"<p>{escape(note)}</p>" for note in report["warnings"])
    if notices:
        notices = f"<aside><b>Проверено не всё</b>{notices}</aside>"
    if director.get("warnings"):
        notices += "<aside>" + "".join(f"<p>{escape(n)}</p>" for n in director["warnings"]) + "</aside>"
    sections = [
        ("plan", "План проверки", _review_plan(report.get("reviewProfile"))),
        ("picture", "Качество", "<section><h2>Контроль качества</h2>"
         + _checks(qa, report["faces"], out/"quality", budget) + "</section>"),
        ("edits", "Исправления", _repairs(report["repair"], out/"repair", budget)),
        ("gemini", "Gemini", _gemini(report.get("gemini"))),
        ("opening", "Начало", _opening(report.get("opening"), out/"opening")),
        ("frames", "Кадры", _frames(report.get("frames"), out/"frames")),
        ("direction", "Режиссура", _direction(director, duration)),
        ("audience", "Удержание", _audience(report["retention"], duration)),
        ("vision", "Модель", _vision(report["vision"])),
    ]
    links = "".join(f'<a href="#{key}">{label}</a>' for key, label, content in sections if content)
    body = "".join(content.replace("<section>", f'<section id="{key}">', 1)
                   for key, _, content in sections)
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Разбор ролика · Reel Studio</title><style>{_STYLE}</style></head>
<body><main><header><b>Reel Studio</b><h1>Разбор ролика</h1>
<p>{_stamp(duration)} &nbsp;·&nbsp; {qa["width"]} × {qa["height"]} &nbsp;·&nbsp;
Рекомендаций по монтажу · {len(director["recommendations"])}</p><nav>{links}</nav></header>
{notices}{body}
<footer>Таймкоды отсчитаны от начала ролика. Просмотрите отмеченные моменты и весь итоговый файл.
В отчёт могут входить кадры исходного видео и данные просмотров.</footer>
</main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("video", type=Path, help="Local MP4, MOV or WebM, up to 30 minutes")
    parser.add_argument("--out", "-o", required=True, type=Path, help="New folder for private reports")
    parser.add_argument("--project", type=Path, help="Trusted project used for this full export")
    parser.add_argument("--model", help="Opt in to a local Ollama vision model")
    parser.add_argument("--gemini-upload", action="store_true",
                        help="Send this complete MP4, including audio, to Google Gemini once. Charges may apply.")
    parser.add_argument("--frames", action="store_true", help="Prepare a private contact sheet and viewing checklist")
    parser.add_argument("--opening", action="store_true", help="Inspect the first eight seconds locally at 4 fps")
    review_script.add_arguments(parser)
    gemini_format.add_arguments(parser)
    parser.add_argument("--retention", type=Path, help="Local UTF-8 audience retention CSV")
    parser.add_argument("--no-faces", action="store_true", help="Skip Apple Vision")
    parser.add_argument("--fix", action="store_true", help="Repair a copy and render if changed")
    parser.add_argument("--lock-track", action="append", type=int, default=[], choices=range(32),
                        metavar="TRACK", help="Preserve a zero-based track during repair. Repeat as needed")
    args = parser.parse_args()
    try:
        csv = None
        if args.retention:
            with _file(args.retention).open("rb") as stream:
                raw = stream.read(2*1024*1024+1)
            if len(raw) > 2*1024*1024:
                raise ValueError("Provide up to 2 MiB of UTF-8 CSV data")
            csv = raw.decode("utf-8-sig")
        result = review(args.video, args.out, project=args.project, model=args.model,
                        csv_text=csv, faces=not args.no_faces, fix=args.fix, locked=args.lock_track,
                        gemini=args.gemini_upload, frames=args.frames, opening=args.opening,
                        script=args.script, allow_script=args.allow_script, review_format=args.review_format)
        print(json.dumps(dict(output=str(args.out.expanduser()), files=["review.json", "review.html"],
                              quality=result["quality"]["summary"], warnings=result["warnings"],
                              gemini=bool(result["gemini"]), frames=bool(result["frames"]),
                              opening=bool(result["opening"]),
                              repaired=bool((result["repair"] or {}).get("video"))), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
