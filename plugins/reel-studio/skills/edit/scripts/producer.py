"""Assemble a clean story cut, then finish the approved cut on a fresh timeline."""
import argparse
import copy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unicodedata

import auto_edit
import project
import review_script
import timeline
import visual_repair
from tracks import bus


def _json(path):
    if not path.is_file() or path.stat().st_size > 16 * 1024**2:
        raise ValueError("Provide a small local project or decision file")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _new(folder):
    folder = Path(folder).expanduser().absolute()
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    return folder.resolve(strict=True)


def _write(path, text):
    with path.open("x", encoding="utf-8") as file:
        file.write(text + "\n")


def _digest(file):
    digest = sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _base(data, track, keep_audio):
    """Use one main picture lane and narration. Never mistake a new solo for the approved mix."""
    picture = [c for c in data["clips"] if c["kind"] in {"video", "image"}]
    if not picture:
        raise ValueError("Choose a project with a primary video or still")
    if track is None:
        track = min(c["track"] for c in picture)
    if not any(c["track"] == track for c in picture):
        raise ValueError("The chosen story track is empty")
    def keep(c):
        return ((c["kind"] in {"video", "image"} and c["track"] == track)
                or (c["kind"] == "audio" and (keep_audio or c.get("role") == "voice")))
    base = dict(data, clips=[c for c in data["clips"] if keep(c)])
    lanes = {str(c["track"]) for c in base["clips"]}
    if any(v.get("solo") and k not in lanes for k, v in data.get("trackSettings", {}).items()):
        raise ValueError("Resolve solo tracks outside the story cut before approval")
    if data.get("trackSettings", {}).get(str(track), {}).get("hidden"):
        raise ValueError("Show the selected story lane first")
    return base, track


def _fingerprint(base):
    # Include active mix, resolved input paths, timing and source bytes, not marker names.
    active = bus(base)
    view = {k: active[k] for k in ("width", "height", "fps", "background", "clips")}
    media = {p: _digest(Path(p)) for p in sorted({c["path"] for c in view["clips"]})}
    payload = json.dumps([view, media], allow_nan=False, sort_keys=True).encode()
    return sha256(payload).hexdigest()


def _plain(value):
    # Private media names and transcripts are data, never active Markdown.
    text = "".join(" " if unicodedata.category(c).startswith("C") else c for c in str(value))
    for ch in "\\`*_[]<>|!#":
        text = text.replace(ch, "\\" + ch)
    return text


def _cut_sheet(base, brief, transcript, token):
    rows = ["# Согласование черновика", "", _plain(brief), "",
            "[Посмотреть монтаж без титров и перебивок](cut/export.mp4) · "
            "[Монтажный лист](cut/build.md)", "",
            "| В ролике, с | Исходник | В исходнике, с |", "|---|---|---|"]
    for clip in sorted(base["clips"], key=lambda c: c["at"]):
        start, duration = clip["at"], clip["duration"]
        offset = clip["offset"]
        span = "Фото" if clip["kind"] == "image" else f'{offset:.2f}–{offset + duration*clip["speed"]:.2f}'
        rows.append(f'| {start:.2f}–{start+duration:.2f} | {_plain(Path(clip["path"]).name)} | {span} |')
    if transcript:
        rows.extend(["", "## Выбранные реплики", ""])
        for row in transcript:
            rows.append(f'- {row["at"]:.2f} с · {_plain(row["text"])}')
    rows.extend(["", "## Перед оформлением", "",
                 "- Понятно ли по первым секундам, что получит зритель?",
                 "- Сохранился ли смысл фраз и порядок аргументов после сокращения?",
                 "- Что оставить, убрать или переставить? Проверьте начало и конец каждого слова.",
                 "", f"Код этой версии `{token}`. Он не означает, что монтаж одобрен."])
    return "\n".join(rows)


def draft(args):
    """Prepare a separate content-only preview and preserve the original layered proposal."""
    if bool(args.project) == bool(args.media):
        raise ValueError("Supply recordings or --project, not both")
    if args.memory_library is not None and not args.channel:
        raise ValueError("Select --channel with --memory-library")
    if args.project and any((args.channel is not None, args.language, args.no_speech, args.srt, args.size,
                             args.basic, args.end_with, args.exclude, args.topic, args.broll)):
        raise ValueError("Edit options apply only when building from recordings")
    if not args.project and not args.brief.strip():
        raise ValueError("Describe the cut with --brief")
    out = _new(args.out)
    warnings, transcript = [], []
    if args.project:
        source = args.project.expanduser().resolve(strict=True)
        raw = _json(source)
        folder = _new(out/"assembly")
        visual_repair._relink(raw, source.parent, folder)
        auto_edit.save(folder/"project.json", raw)
    else:
        opts = argparse.Namespace(**vars(args))
        opts.no_render, opts.out = True, out/"assembly"
        result = auto_edit.build(opts, reserve_graphics=True)
        warnings = result["warnings"]
        transcript = _json(opts.out/"review.json")["cuts"]
    assembly = out/"assembly"/"project.json"
    data = project.validate(_json(assembly), assembly.parent)
    base, track = _base(data, args.track, args.keep_audio)
    fingerprint = _fingerprint(base)
    movie = timeline.render(base, assembly.parent, out/"cut")
    case = dict(version=1, track=track, keepAudio=args.keep_audio,
                fingerprint=fingerprint, preview=_digest(movie), brief=args.brief)
    token = _token(case)
    _write(out/"cut.md", _cut_sheet(base, args.brief, transcript, token))
    auto_edit.save(out/"decision.json", case)
    return dict(status="awaiting_cut_review", cut=token, preview=str(movie), sheet=str(out/"cut.md"),
                assembly=str(assembly), track=track, warnings=warnings)


def _token(case):
    return sha256(json.dumps(case, sort_keys=True).encode()).hexdigest()[:16]


def _approved(args):
    folder = args.draft.expanduser().resolve(strict=True)
    case = _json(folder/"decision.json")
    if (case.get("version") != 1 or args.approved_cut != _token(case)
            or case["preview"] != _digest(folder/"cut"/"export.mp4")):
        raise ValueError("Choose the exact draft that was reviewed")
    source = (args.project or folder/"assembly"/"project.json").expanduser().resolve(strict=True)
    raw = _json(source)
    data = project.validate(raw, source.parent)
    base, _ = _base(data, case["track"], case["keepAudio"])
    if case["fingerprint"] != _fingerprint(base):
        raise ValueError("The story or its media changed. Preview a fresh draft before finishing")
    return case, raw, source


def _previous(path, cut):
    if not path:
        return None
    data = _json(path.expanduser()/"delivery.json")
    if data.get("schema") != 1 or data.get("cut") != cut:
        raise ValueError("Compare only deliveries from the same reviewed draft")
    for key in ("errors", "warnings"):
        if type(data.get(key)) is not int or data[key] < 0:
            raise ValueError("Invalid previous review summary")
    return data


def _review_export(movie, out, args, previous):
    import film_review
    report = film_review.review(movie, out/"review", project=out/"project.json",
                                frames=True, opening=not args.no_opening, gemini=args.gemini_upload,
                                script=args.script, allow_script=args.allow_script, fix=args.fix,
                                locked=args.lock_track, faces=not args.no_faces)
    qa = report["quality"]
    ai = report["gemini"]
    data = dict(schema=1, cut=args.approved_cut, duration=qa["duration"],
                errors=qa["summary"]["errors"], warnings=qa["summary"]["warnings"],
                geminiReviewed=bool(ai), framesReady=bool(report["frames"]),
                comparedLines=len((ai or {}).get("coverage", [])),
                laterSamples=len((report.get("opening") or {}).get("rest_frames", [])),
                openingSamples=len((report.get("opening") or {}).get("frames", [])))
    lines = ["# Просмотр перед выпуском", "", "[Ролик](export/export.mp4) · "
             "[Отчёт по сценам](review/review.html) · [Монтажный лист](export/build.md)", "",
             f'Версия монтажа `{args.approved_cut}` · {data["duration"]:.2f} с',
             "", f'Технические проверки · ошибок {data["errors"]}, предупреждений {data["warnings"]}.']
    if previous:
        lines += ["", "## Изменения с прошлого экспорта", "",
                  f'Ошибки {previous["errors"]} → {data["errors"]}. '
                  f'Предупреждения {previous["warnings"]} → {data["warnings"]}.',
                  "Сравните также обе версии на слух и на соседних кадрах."]
    if report["frames"]:
        lines += ["", "[Карта кадров](review/frames/contact-sheet.jpg) · "
                  "[Моменты для просмотра и прослушивания](review/frames/review.md)"]
        if not report["frames"]["hasAudio"]:
            lines += ["", "Звуковая дорожка отсутствует. Проверьте, запланирован ли немой ролик."]
    if report.get("opening"):
        lines += ["", f'[Первые секунды · кадров {data["openingSamples"]}](review/opening/opening.jpg)', ""]
        if data["laterSamples"]:
            lines += [f'[До финала · кадров {data["laterSamples"]}](review/opening/review.md)', ""]
        lines.extend("- " + _plain(item) for item in report["opening"]["observations"])
    for item in report["warnings"]:
        lines += ["", "**Внимание.** " + _plain(item)]
    observed = qa["issues"] + (report["faces"] or {}).get("issues", [])
    observed.sort(key=lambda i: ({"error": 0, "warning": 1}.get(i.get("severity"), 2), i.get("start", 0)))
    for title, items in (("Что проверить в кадре", observed),
                         ("Темп и композиция", report["director"]["recommendations"])):
        if items:
            lines += ["", "## " + title, ""]
            for item in items[:10]:
                at = film_review._stamp(item.get("start", item.get("time", 0)))
                lines.append(f'- [ ] {at} · {_plain(item["message"])}')
            if len(items) > 10:
                lines += ["", "Остальные замечания есть в отчёте по сценам."]
    if ai:
        lines += ["", "## Мнение Gemini о первом экспорте этой версии", "", _plain(ai["summary"]), ""]
        for item in ai["notes"]:
            lines.append(f'- [ ] {film_review._range(item)} · {_plain(item["issue"])} '
                         f'→ {_plain(item["suggestion"])}')
        for item in review_script.line_notes(ai):
            stamp = film_review._range(item) if "start" in item else "Без таймкода"
            lines.append(f'- [ ] {stamp} · {_plain(item["message"])}')
    else:
        lines += ["", "Разбора Gemini нет. Сверьте изображение и звук при воспроизведении."]
    repair = report["repair"]
    if repair:
        lines += ["", f'Исправлений в копии {len(repair["changes"])}. Пропущено {len(repair["skipped"])}.']
        if repair["video"]:
            lines += ["", "[Сравнить с исправленной копией](review/repair/export/export.mp4). "
                      "Замечания выше относятся к исходному экспорту."]
    lines += ["", "## Финальный просмотр", "",
              "- [ ] В начале понятна тема, финал выполняет обещание.",
              "- [ ] Слышны целые фразы. Склейки и перебивки согласованы с речью.",
              "- [ ] Титры читаются. Важные детали и лица видны на экране телефона.",
              "- [ ] Сверены факты, права на материалы и выбранная версия для выдачи."]
    _write(out/"review.md", "\n".join(lines))
    auto_edit.save(out/"delivery.json", data)
    return dict(review=str(out/"review.md"), report=str(out/"review"/"review.html"),
                checks=data, warnings=report["warnings"])


def finish(args):
    _, raw, source = _approved(args)
    args.script = review_script.approved(args.script, args.allow_script, args.gemini_upload)
    previous = _previous(args.compare, args.approved_cut)
    out = _new(args.out)
    copy_data = copy.deepcopy(raw)
    visual_repair._relink(copy_data, source.parent, out)
    auto_edit.save(out/"project.json", copy_data)
    movie = timeline.render(copy_data, out, out/"export")
    # Keep the rendered project and original inputs separate from automated changes.
    result = dict(status="needs_review", cut=args.approved_cut, video=str(movie),
                  project=str(out/"project.json"), build=str(movie.parent/"build.md"))
    result.update(_review_export(movie, out, args, previous))
    return result


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    first = actions.add_parser("draft", allow_abbrev=False, help="Prepare a clean story cut for review")
    first.add_argument("media", type=Path, nargs="*")
    first.add_argument("--project", type=Path, help="Use an existing project instead of recordings")
    first.add_argument("--brief", default="")
    first.add_argument("--track", type=int, choices=range(32), metavar="N",
                       help="Primary zero-based picture track. Defaults to the lowest picture lane")
    first.add_argument("--keep-audio", action="store_true", help="Keep audio beds as well as narration")
    first.add_argument("--language")
    first.add_argument("--no-speech", action="store_true")
    first.add_argument("--srt", action="append", type=Path, default=[])
    first.add_argument("--broll", action="append", type=Path, default=[])
    first.add_argument("--topic", default="")
    first.add_argument("--exclude", action="append", default=[])
    first.add_argument("--end-with", default="")
    first.add_argument("--basic", action="store_true")
    first.add_argument("--size")
    first.add_argument("--channel", help="Use approved channel defaults on a new assembly from recordings")
    first.add_argument("--memory-library", type=Path, help="Local director memory folder for this channel")
    last = actions.add_parser("finish", allow_abbrev=False, help="Render the approved story with its overlays")
    last.add_argument("draft", type=Path)
    last.add_argument("--approved-cut", required=True, help="Cut ID from the draft after creator approval")
    last.add_argument("--project", type=Path, help="Decorated copy of the proposed assembly")
    last.add_argument("--compare", type=Path, help="Previous delivery folder for this approved cut")
    last.add_argument("--gemini-upload", action="store_true",
                      help="Send this complete export with audio to Google once. API fees may apply")
    review_script.add_arguments(last)
    last.add_argument("--no-opening", action="store_true", help="Skip the local 4 fps opening guide")
    last.add_argument("--no-faces", action="store_true", help="Skip local Apple Vision")
    last.add_argument("--fix", action="store_true", help="Try deterministic title repairs in a separate copy")
    last.add_argument("--lock-track", action="append", type=int, default=[], choices=range(32), metavar="N",
                      help="Leave this track untouched during repairs. Repeat as needed")
    for action in (first, last):
        action.add_argument("--out", "-o", type=Path, required=True, help="Fresh working directory")
    args = parser.parse_args(argv)
    return draft(args) if args.action == "draft" else finish(args)


if __name__ == "__main__":
    try:
        print(json.dumps(cli(), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"Producer failed: {error}", file=sys.stderr)
        sys.exit(1)
