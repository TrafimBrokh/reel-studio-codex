"""Assemble a clean story cut, then finish the approved cut on a fresh timeline."""
import argparse
import copy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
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


def _short_project(assembly, out, hook):
    import short_captions

    raw = _json(assembly)
    if hook is not None and any(c["id"] == "title" for c in raw["clips"]):
        raise ValueError("Choose one opening title in the brief or --hook")
    # Keep the Producer graphics lane available under the new caption plates.
    settings = raw.setdefault("trackSettings", {})
    for lane, name in (("1", "Cutaways"), ("2", "Titles"), ("3", "Graphics")):
        settings.setdefault(lane, {"name": name})
    source = assembly.with_name("for-captions.json")
    auto_edit.save(source, raw)
    words = json.loads(assembly.with_name("words.json").read_bytes())
    return short_captions.build(source, words, out/"captions", replace=True, hook=hook)


def draft(args):
    """Prepare a separate content-only preview and preserve the original layered proposal."""
    if bool(args.project) == bool(args.media):
        raise ValueError("Supply recordings or --project, not both")
    if args.memory_library is not None and not args.channel:
        raise ValueError("Select --channel with --memory-library")
    if args.project and any((args.channel is not None, args.language, args.no_speech, args.srt, args.size,
                             args.basic, args.end_with, args.exclude, args.topic, args.broll,
                             getattr(args, "cutaway_library", None),
                             args.delivery != "off", args.adaptive_opening,
                             args.talking_head, args.words, args.intimate, args.rapid_opening,
                             args.trim_fillers, args.short_captions, args.hook is not None)):
        raise ValueError("Edit options apply only when building from recordings")
    if args.hook is not None and not args.short_captions:
        raise ValueError("--hook requires --short-captions")
    if args.delivery != "off" and args.no_speech:
        raise ValueError("Delivery comparison requires spoken takes")
    if not args.talking_head and any((args.words, args.intimate, args.rapid_opening, args.adaptive_opening,
                                      args.trim_fillers, args.short_captions)):
        raise ValueError("Use --talking-head for word-timed editing and --short-captions")
    if args.talking_head and args.no_speech:
        raise ValueError("--talking-head requires speech")
    if not args.project and not args.brief.strip():
        raise ValueError("Describe the cut with --brief")
    out = _new(args.out)
    warnings, transcript, analysis = [], [], {}
    if args.project:
        source = args.project.expanduser().resolve(strict=True)
        raw = _json(source)
        folder = _new(out/"assembly")
        visual_repair._relink(raw, source.parent, folder)
        auto_edit.save(folder/"project.json", raw)
    else:
        opts = argparse.Namespace(**vars(args))
        opts.no_render, opts.out = True, out/"assembly"
        try:
            result = auto_edit.build(opts, reserve_graphics=True)
        except Exception:
            # This call alone created the draft folder. Do not erase partial work.
            try:
                out.rmdir()
            except OSError:
                pass
            raise
        warnings = result["warnings"]
        analysis = _json(opts.out/"review.json")
        transcript = analysis["cuts"]
    assembly = out/"assembly"/"project.json"
    if args.short_captions:
        assembly = _short_project(assembly, out, args.hook)
    data = project.validate(_json(assembly), assembly.parent)
    base, track = _base(data, args.track, args.keep_audio)
    fingerprint = _fingerprint(base)
    movie = timeline.render(base, assembly.parent, out/"cut")
    case = dict(version=1, track=track, keepAudio=args.keep_audio,
                fingerprint=fingerprint, preview=_digest(movie), brief=args.brief)
    if not args.project:
        case["assemblyReview"] = _digest(out/"assembly"/"review.json")
    if args.delivery != "off":
        case["delivery"] = args.delivery
    if args.adaptive_opening:
        case["adaptiveOpening"] = True
    if args.talking_head:
        case.update(talkingHead=True, shortCaptions=args.short_captions,
                    style="intimate" if args.intimate else "rapid" if args.rapid_opening else None,
                    words=_digest(out/"assembly"/"words.json"))
    token = _token(case)
    sheet = _cut_sheet(base, args.brief, transcript, token)
    if args.delivery != "off" or args.adaptive_opening:
        notes = ["", "## Монтажные решения", "", "[Подробные измерения](assembly/review.json)"]
        if args.delivery != "off":
            decisions = analysis["delivery"]["decisions"]
            notes += ["", f"Сравнение подачи · {args.delivery}. Групп повторов · {len(decisions)}."]
            for decision in decisions:
                index = decision["retakeIndex"]
                chosen = next(x for x in analysis["retakes"][index] if x["selected"])
                notes.append(f'- {_plain(decision["file"])} · {chosen["start"]:.2f} с · '
                             f'{_plain(decision["status"])} · {_plain(decision["reason"])}')
        if args.adaptive_opening:
            mode = analysis["broll"]["opening"]["mode"]
            notes += ["", "Первые пять секунд · " + _plain(mode) + ". "
                      "Проверьте вставки в многослойном проекте. Черновик содержит основную дорожку."]
        sheet += "\n" + "\n".join(notes) + "\n"
    _write(out/"cut.md", sheet)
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
    layer = "captions" if case.get("shortCaptions") is True else "assembly"
    source = (args.project or folder/layer/"project.json").expanduser().resolve(strict=True)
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
                                locked=args.lock_track, faces=not args.no_faces,
                                **({"review_format": args.review_format} if getattr(args, "review_format", None) else {}))
    import review_loop
    verdict = review_loop.record(report, out, cut=args.approved_cut, previous=args.compare)
    qa = report["quality"]
    ai = report["gemini"]
    silent = (report.get("frames") or {}).get("hasAudio") is False
    data = dict(schema=1, cut=args.approved_cut, duration=qa["duration"],
                errors=qa["summary"]["errors"], warnings=qa["summary"]["warnings"],
                geminiReviewed=bool(ai), framesReady=bool(report["frames"]),
                comparedLines=len((ai or {}).get("coverage", [])),
                laterSamples=len((report.get("opening") or {}).get("rest_frames", [])),
                openingSamples=len((report.get("opening") or {}).get("frames", [])))
    data.update(verdict=verdict["verdict"], fixCount=len(verdict["fixes"]))
    lines = ["# Просмотр перед выпуском", "", "[Ролик](export/export.mp4) · "
             "[Отчёт по сценам](review/review.html) · [Монтажный лист](export/build.md)", "",
             f'Версия монтажа `{args.approved_cut}` · {data["duration"]:.2f} с',
             "", f'Технические проверки · ошибок {data["errors"]}, предупреждений {data["warnings"]}.']
    lines += ["", f'[Разбор правок · {data["verdict"]}](verdict.md) · [Решения по монтажу](build.md)']
    if report.get("reviewProfile"):
        data["reviewProfile"] = profile = report["reviewProfile"]
        lines += ["", "## Проверка формата · " + _plain(profile["format"]), ""]
        if not ai:
            lines += ["Список для локальной проверки. Ответа Gemini нет.", ""]
        lines += ["- [ ] " + _plain(item) for item in profile["checklist"]]
    if (out/"talking-check.json").is_file():
        data["talkingCheck"] = _json(out/"talking-check.json")["status"]
        lines += ["", f'[Проверка первых секунд · {data["talkingCheck"]}](talking-check.json)']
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
        playback = "Проверьте изображение без звука." if silent else "Сверьте изображение и звук при воспроизведении."
        lines += ["", "Разбора Gemini нет. " + playback]
    repair = report["repair"]
    if repair:
        lines += ["", f'Исправлений в копии {len(repair["changes"])}. Пропущено {len(repair["skipped"])}.']
        if repair["video"]:
            lines += ["", "[Сравнить с исправленной копией](review/repair/export/export.mp4). "
                      "Замечания выше относятся к исходному экспорту."]
    lines += ["", "## Финальный просмотр", "",
              "- [ ] В начале понятна тема, финал выполняет обещание.",
              ("- [ ] Склейки понятны без звука. Отсутствие аудио задумано." if silent else
               "- [ ] Слышны целые фразы. Склейки и перебивки согласованы с речью."),
              "- [ ] Титры читаются. Важные детали и лица видны на экране телефона.",
              "- [ ] Сверены факты, права на материалы и выбранная версия для выдачи."]
    _write(out/"review.md", "\n".join(lines))
    auto_edit.save(out/"delivery.json", data)
    return dict(review=str(out/"review.md"), report=str(out/"review"/"review.html"),
                checks=data, warnings=list(report["warnings"]), verdict=verdict["verdict"],
                verdictFile=str(out/"verdict.json"))


def _package(args, out):
    """Include just the verified assets explicitly selected for this delivery."""
    import publish_assets

    files = {}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        if args.cover:
            decision = publish_assets.copy_selection(args.cover.expanduser(), stage/"cover")
            files["cover"] = str(out/"cover"/"cover.png")
        if args.kit:
            kit = publish_assets.copy_kit(args.kit.expanduser(), stage/"kit")
            if args.cover and "cover" in kit and kit["cover"] != decision:
                raise ValueError("The chosen cover and the kit cover decisions differ")
            files["kit"] = str(out/"kit"/"kit.json")
        for name in files:
            (stage/name).rename(out/name)
    return files


def _ledger(args, out, case, result):
    import build_book

    # An old draft has no trusted sidecars. Changed transcripts should never
    # supply timing evidence for a new delivery of an approved story.
    folder = args.draft.expanduser().resolve(strict=True)/"assembly"
    sidecars = {}
    for key, name, field in (("assemblyReview", "review.json", "assembly"), ("words", "words.json", "words")):
        if key in case:
            path = folder/name
            if (not folder.is_symlink() and not path.is_symlink() and path.is_file()
                    and _digest(path) == case[key]):
                sidecars[field] = path
            else:
                result.setdefault("warnings", []).append(f"Skipped changed or missing draft {name}")
    evidence = [out/name for name in ("verdict.md", "verdict.json", "talking-check.json",
                                       "cover/cover.png", "kit/kit.md") if (out/name).is_file()]
    return build_book.write_book(out/"project.json", out/"build.md", track=case["track"],
                                 evidence=evidence, **sidecars)


def finish(args):
    case, raw, source = _approved(args)
    style = args.talking_check
    if style == "draft" and not args.no_faces:
        style = case.get("style")
        if style not in ("rapid", "intimate"):
            raise ValueError("Choose --talking-check rapid or --talking-check intimate")
    args.script = review_script.approved(args.script, args.allow_script, args.gemini_upload)
    previous = _previous(args.compare, args.approved_cut)
    out = _new(args.out)
    assets = _package(args, out) if args.cover or args.kit else {}
    copy_data = copy.deepcopy(raw)
    visual_repair._relink(copy_data, source.parent, out)
    auto_edit.save(out/"project.json", copy_data)
    movie = timeline.render(copy_data, out, out/"export")
    # Keep the rendered project and original inputs separate from automated changes.
    result = dict(status="needs_review", cut=args.approved_cut, video=str(movie),
                  project=str(out/"project.json"), build=str(movie.parent/"build.md"))
    result.update(assets)
    if style and not args.no_faces:
        import talking_check
        try:
            check = talking_check.analyze(movie, style)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            # A failed optional detector must not prevent the main review.
            check = dict(status="unknown", style=style, notes=["Check the opening manually. Sampling failed."])
        auto_edit.save(out/"talking-check.json", check)
        result["talkingCheck"] = str(out/"talking-check.json")
    result.update(_review_export(movie, out, args, previous))
    if style and args.no_faces:
        result.setdefault("warnings", []).append("Skipped --talking-check because --no-faces is set")
    result["book"] = str(_ledger(args, out, case, result))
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
    first.add_argument("--cutaway-library", type=Path, help="Verify indexed videos and respect annotated ranges")
    first.add_argument("--topic", default="")
    first.add_argument("--exclude", action="append", default=[])
    first.add_argument("--end-with", default="")
    first.add_argument("--basic", action="store_true")
    first.add_argument("--size")
    auto_edit.talking_head_options(first)
    first.add_argument("--short-captions", action="store_true",
                       help="Add short word-highlighted captions to a --talking-head draft")
    first.add_argument("--hook", help="Editable opening title for --short-captions")
    first.add_argument("--channel", help="Use approved channel defaults on a new assembly from recordings")
    first.add_argument("--memory-library", type=Path, help="Local director memory folder for this channel")
    last = actions.add_parser("finish", allow_abbrev=False, help="Render the approved story with its overlays")
    last.add_argument("draft", type=Path)
    last.add_argument("--approved-cut", required=True, help="Cut ID from the draft after creator approval")
    last.add_argument("--project", type=Path, help="Decorated copy of the proposed assembly")
    last.add_argument("--compare", type=Path, help="Previous delivery folder for this approved cut")
    last.add_argument("--cover", type=Path, help="Local cover_select.py selection directory")
    last.add_argument("--kit", type=Path, help="Copy a verified publish_kit.py draft directory")
    last.add_argument("--talking-check", nargs="?", const="draft", choices=("rapid", "intimate", "draft"),
                      help="Review opening faces and pace with the chosen or saved draft style")
    import gemini_format
    gemini_format.add_arguments(last)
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
