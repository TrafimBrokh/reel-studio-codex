"""Audit a director brief against a local timeline and optional finished video."""
import argparse
import copy as copying
import json
import math
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

import director
import project as timeline
import stock
from tracks import bus


def _load(project):
    if isinstance(project, dict):
        return copying.deepcopy(project), Path.cwd()
    path = Path(project).expanduser().resolve(strict=True)
    return json.loads(path.read_bytes()), path.parent


def _channels(clip, field):
    values = {0: clip[field]}
    values.update((k["t"], k[field]) for k in clip["keyframes"] if field in k)
    return set(values.values())


def _gaps(visuals, end, fps):
    cursor = 0
    for clip in visuals:
        start = round(clip["at"] * fps)
        if start > cursor:
            yield dict(at=cursor/fps, duration=(start-cursor)/fps)
        cursor = max(cursor, round((clip["at"]+clip["duration"])*fps))
    if cursor < end:
        yield dict(at=cursor/fps, duration=(end-cursor)/fps)


def _probe(path):
    """Probe the produced video separately, without reading network playlists."""
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Expected an export file")
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        "-format_whitelist", "mov,matroska,webm", "-show_format", "-show_streams",
        "-of", "json", str(path)], timeout=30, stderr=subprocess.DEVNULL))
    stream = next(s for s in data["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic"))
    w, h = stream["width"], stream["height"]
    if any(abs(s.get("rotation", 0)) % 180 == 90 for s in stream.get("side_data_list", [])):
        w, h = h, w
    duration = float(stream.get("duration") or data["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Missing video duration")
    try:
        fps = float(Fraction(stream["avg_frame_rate"])) or None
    except (ValueError, KeyError, ZeroDivisionError, OverflowError):
        fps = None
    family = data["format"]["format_name"].split(",")
    container = next((f for f in ("mp4", "webm", "mov") if f in family and path.suffix.lower() == "."+f), None)
    return dict(size=[w, h], seconds=duration, fps=fps, format=container,
                audio=any(s["codec_type"] == "audio" for s in data["streams"]))


# Only mark a clause as fully understood when its words belong to a checked
# directive. Report offsets instead of exporting the prompt or literal copy.
_COPY = r"""(?:title|hook|intro|cta|outro|end card|captions?|subtitles?|финал\w*|призыв\w*|заголов\w*|надпис\w*|текст\w*|хук|титр\w*|субтитр\w*)\s*[:=]?\s*(?:"[^"]*"|«[^»]*»|“[^”]*”|'[^']*')"""
_WORDS = re.compile(r"""\b(?:
    cut(?:s)?\s+every|each|every|по|кажды\w*|через|last|последн\w*|
    (?:vertical|portrait|вертикальн\w*)(?:\s+(?:video|clip|ролик\w*|видео)(?:\s+(?:на|for)(?=\s+\d))?)?|
    square|квадрат\w*|horizontal|landscape|widescreen|горизонтальн\w*|широкоэкран\w*|
    full\s+frame|no\s+crop|contain|без\s+обрезки|целиком|
    monochrome|black\s+and\s+white|b\&w|ч/б|черно[- ]бел\w*|warm|тепл\w*|cool|холодн\w*|
    vivid|ярк\w*|насыщенн\w*|blur|размыт\w*|zoom|push\s+in|зум\w*|приближен\w*|
    loop|repeat|зацикли\w*|повтор\w*|fades?|затухан\w*|затемнен\w*|фейд\w*|
    (?:no\s+|without\s+|без\s+)?(?:music|soundtrack|музык\w*|саундтрек\w*|captions?|subtitles?|субтитр\w*)|
    (?:source|original|оригинал\w*|исходн\w*\s+звук\w*)\s*(?:volume|at|на|громкост\w*)?\s*[:=]?\s*(?=\d+%)|
    mute(?:\s+(?:original|source|video))?|muted|silent|no\s+sound|without\s+sound|no\s+audio|
    без\s+(?:(?:исходного|оригинального)\s+)?звука|
    reverse\s+order|обратн\w*\s+порядк\w*|наоборот|(?:order|порядок)\s*[:=]?\s*\d+(?:\s*[,>→]\s*\d+)*|
    \d+(?:[.,]\d+)?\s*(?:fps|к/с|кадр\w*\s+в\s+секунду|[xх×](?:\s+speed)?)|
    9\s*:\s*16|16\s*:\s*9|4\s*:\s*5|1\s*:\s*1
)\b""", re.I | re.X)


def _requirements(brief, count, size, fmt):
    timeline.string(brief, 8000, "brief")
    clean = re.sub(r"\b"+_COPY, lambda m: " "*len(m[0]), brief, flags=re.I)
    unresolved = []
    try:
        requested = director.parse(brief, count)
        # Missing input lists prevent order verification, including explicit indices
        # beyond the number of sources that survived the edit.
        director.check(requested, max([count] + requested.get("order", [])))
    except (ValueError, OverflowError):
        requested = {}
        unresolved.append([0, len(brief)])
    else:
        residual = clean.lower().replace("ё", "е")
        # A single director value cannot certify multiple competing instructions.
        if (len(re.findall(r"\b"+director.TIME, residual)) >
                sum(k in requested for k in ("seconds", "shotSeconds")) or
                len(re.findall(r"\b(?:9\s*:\s*16|16\s*:\s*9|1\s*:\s*1|4\s*:\s*5)\b", residual)) > 1):
            unresolved.append([0, len(brief)])
        if (re.search(r"\b(?:vertical|portrait|вертикальн\w*)\b", residual) and
                (requested.get("aspect") != "9:16" or
                 re.search(r"\b(?:square|квадрат\w*|horizontal|landscape|widescreen|горизонтальн\w*|широкоэкран\w*)\b", residual))):
            unresolved.append([0, len(brief)])
        if re.search(r"\b(?:no sound|without sound|silent|mute(?! (?:source|original|video))|muted|no audio|"
                     r"без звука|отключи звук|выключи звук)\b", residual):
            requested["silent"] = True
        for name, pattern in director.EDGE_FADES.items():
            if name in requested:
                residual = re.sub(rf"\b(?:(?:no|without|без|не)\s+)?(?:{pattern})\b",
                                  lambda m: " "*len(m[0]), residual)
        for pattern in (_WORDS, r"\b"+director.TIME, r"\b\d+\s*%"):
            residual = re.sub(pattern, lambda m: " "*len(m[0]), residual)
        unresolved.extend([m.start(), m.end()] for m in re.finditer(r"\w+(?:\s+\w+)*", residual))
        if not requested and not unresolved:
            unresolved.append([0, len(brief)])
    if size is not None:
        if isinstance(size, str) and re.fullmatch(r"\d{2,4}x\d{2,4}", size):
            size = list(map(int, size.split("x")))
        if not isinstance(size, (list, tuple)) or len(size) != 2 or any(type(n) != int for n in size):
            raise ValueError("Expected WIDTHxHEIGHT")
        requested["size"] = list(size)
    if fmt is not None:
        if fmt not in ("mp4", "webm", "mov"):
            raise ValueError("Unsupported export format")
        requested["format"] = fmt
    return requested, unresolved


def _ratio(size):
    w, h = size
    divisor = math.gcd(w, h)
    return f"{w//divisor}:{h//divisor}"


def build_report(brief, project, output_path=None, *, media=None, size=None, format=None):
    """Use a project path or an absolute v2 dict. No network, model or writes."""
    raw, root = _load(project)
    sources = [str(Path(p).expanduser().resolve()) for p in (media or [])
               if timeline.MEDIA.get(Path(p).suffix.lower()[1:]) in ("image", "video")]
    checks, assumptions = [], []
    report = dict(checks=checks, assumptions=assumptions)

    def check(field, expected, actual, evidence, scope="project", matches=None):
        status = "unknown" if actual is None else (
            "met" if (expected == actual if matches is None else matches) else "unmet")
        checks.append(dict(field=field, expected=expected, actual=actual, status=status,
                           evidence=evidence, scope=scope))

    def result():
        for state in ("unknown", "unmet"):
            report[state] = [row["field"] for row in checks if row["status"] == state]
        report["status"] = "unmet" if report["unmet"] else "unknown" if report["unknown"] else "met"
        return report

    try:
        edit = bus(timeline.validate(raw, root))
    except (ValueError, KeyError, TypeError, OSError, OverflowError):
        check("assets", True, False, "Timeline, media stream or source range failed validation")
        check("brief", "valid timeline", None, "Repair the project and run the audit again")
        return result()

    clips = sorted(edit["clips"], key=lambda c: c["at"])
    fps = edit["fps"]
    end = max(round((c["at"]+c["duration"])*fps) for c in clips)
    info = {p: timeline.media_info(Path(p)) for p in {c["path"] for c in clips if "path" in c}}
    check("assets", True, True, f"Validated {len(info)} distinct local files and {len(clips)} clip ranges")
    visible = [c for c in clips if c["kind"] != "audio" and max(_channels(c, "opacity")) > 0]
    visuals = [c for c in visible if c["kind"] in ("video", "image")]
    videos = [c for c in visuals if c["kind"] == "video"]
    base = min((c["track"] for c in visuals), default=None)
    main = [c for c in visuals if c["track"] == base]
    cues = [c["text"] for c in visible if c.get("caption")]
    sounds = [c for c in clips if c["kind"] in ("audio", "video") and info[c["path"]]["audio"]]
    beds = [c for c in sounds if c["kind"] == "audio" and c.get("role") != "voice"]
    active = [c for c in sounds if max(_channels(c, "volume")) > 0]
    active_ids = {c["id"] for c in active}
    request, unresolved = _requirements(brief, len(sources) or len(info) or 1, size, format)
    if unresolved:
        check("manualReview", unresolved, None, "Review these zero-based character spans of the brief", "brief")

    canvas = [edit["width"], edit["height"]]
    if "aspect" not in request and "size" not in request:
        assumptions.append(f"Using project framing {_ratio(canvas)}")
    if "fps" not in request:
        assumptions.append(f"Using project rate {fps} fps")
    assumptions.append("Visible means enabled with nonzero opacity. Check occlusion and framing by eye.")
    target = max(end, round(timeline.frames(request.get("seconds", 0), fps)*fps))
    gaps = list(_gaps(visuals, target, fps))
    report["visualGaps"] = gaps
    report["timeline"] = dict(seconds=end/fps, fps=fps, size=canvas, visuals=len(visuals),
                              captions=len(cues), activeAudio=len(active), files=len(info))
    if gaps:
        assumptions.append("Uncovered intervals may be intentional title cards or backgrounds.")

    for field, expected in request.items():
        if field in ("size", "aspect", "seconds", "fps"):
            value = dict(size=canvas, aspect=_ratio(canvas), seconds=end/fps, fps=fps)[field]
            check(field, expected, value, "Canvas and last timeline frame",
                  matches=abs(expected-value) <= .5/fps+1e-8 if field == "seconds" else None)
        elif field in ("title", "cta"):
            matches = [c for c in visible if c["kind"] == "text" and c["text"] == expected
                       and (c["at"] == 0 if field == "title" else round((c["at"]+c["duration"])*fps) == end)]
            check(field, True, bool(matches), "Exact text on the opening or closing frame")
        elif field == "captions":
            lines = [text.strip() for text in expected.split("|")]
            check(field, len(lines), len(cues), "Exact ordered cue comparison", matches=lines == cues)
        elif field == "subtitles":
            check(field, expected, bool(cues), f"{len(cues)} enabled caption clips")
        elif field == "silent":
            check(field, expected, not active, "Mixer has no enabled audio sources, including voice tracks")
        elif field == "audio":
            check(field, expected, any(c["id"] in active_ids for c in beds), "Enabled separate non-voice audio after mixing")
            assumptions.append("A separate audio bed is the soundtrack proxy. Its musical content is unverified.")
        elif field in ("sourceVolume", "audioVolume"):
            group = beds if field == "audioVolume" else [c for c in sounds if c["kind"] == "video"]
            levels = sorted({v for c in group for v in _channels(c, "volume")}) or [0]
            check(field, [expected], levels, "Mixer gain and keyframes on files with audio streams",
                  matches=all(math.isclose(v, expected) for v in levels))
        elif field in ("effect", "fit", "speed"):
            group = videos if field == "speed" else visuals
            values = sorted({c[field] for c in group})
            check(field, [expected], values, "Distinct settings across enabled visual clips")
        elif field == "zoom":
            check(field, expected, any(len(_channels(c, "scale")) > 1 for c in visuals),
                  "Scale animation on an enabled visual")
        elif field in director.EDGE_FADES:
            clip = main[0 if field == "fadeIn" else -1] if main else {}
            check(field, expected, bool(clip.get(field)), "Selected edge on the base track")
        elif field == "fade":
            edges = [bool(main and main[0]["fadeIn"]), bool(main and main[-1]["fadeOut"])]
            targets = [request.get(name, expected) for name in ("fadeIn", "fadeOut")]
            check(field, targets, edges, "Opening and closing fades on the base track")
        elif field == "shotSeconds":
            durations = [round(c["duration"]*fps) for c in main]
            check(field, expected, sorted(set(n/fps for n in durations)), "Base shot lengths, one frame tolerance",
                  matches=bool(main) and all(abs(n-expected*fps) <= 1+1e-8 for n in durations))
        elif field == "order":
            actual = list(dict.fromkeys(sources.index(c["path"])+1 for c in main)) if (
                sources and len(set(sources)) == len(sources) and all(c["path"] in sources for c in main)) else None
            check(field, expected, actual, "First appearance on base track by supplied visual input number")
        elif field == "tail":
            last = {}
            for c in videos:
                last[c["path"]] = c["offset"] + c["duration"]*c["speed"]
            check(field, expected, all(abs(info[p]["duration"]-n) <= 1/fps+.002 for p, n in last.items())
                  if last else None, "Final used source time compared with file end")
        elif field == "loop":
            ranges = sorted((c["path"], c["offset"], c["offset"]+c["duration"]*c["speed"]) for c in videos)
            repeated = any(p == q and stop > start+.001 for (p, _, stop), (q, start, _) in zip(ranges, ranges[1:]))
            check(field, expected, repeated if ranges else None, "Reused source frames, seamlessness unverified")
        elif field != "format":
            check(field, True, None, "No automatic test for this instruction")

    if output_path is None:
        assumptions.append("Only the project was inspected. No export was supplied.")
        if format:
            check("format", format, None, "Awaiting export", "file")
    else:
        try:
            output = _probe(output_path)
        except (OSError, KeyError, TypeError, ValueError, StopIteration, subprocess.SubprocessError):
            check("export", True, False, "Missing or unreadable local video", "file")
        else:
            report["export"] = output
            check("export.size", request.get("size", canvas), output["size"], "Display dimensions", "file")
            if "aspect" in request:
                check("export.aspect", request["aspect"], _ratio(output["size"]), "Display dimensions", "file")
            seconds = request.get("seconds", end/fps)
            check("export.seconds", seconds, output["seconds"], "Video duration within one frame", "file",
                  abs(seconds-output["seconds"]) <= 1/fps+.0001)
            rate = request.get("fps", fps)
            check("export.fps", rate, output["fps"], "Average video frame rate", "file",
                  abs(rate-(output["fps"] or 0)) < .01)
            check("export.audio", bool(active), output["audio"], "Stream presence compared to mixer", "file")
            if format:
                check("format", format, output["format"], "Filename extension and demuxer family", "file")
            assumptions.append("Stream metadata cannot prove scene content, audibility or export provenance.")
    return result()


def stock_for_gap(brief, project, *, allow_pexels=False, query=None, video_id=None, copy=None, media=None):
    """Search only the supplied public query, or fill one measured gap with a selected ID."""
    if allow_pexels is not True:
        raise ValueError("Confirm Pexels network access explicitly")
    if (query is None) == (video_id is None) or (video_id is None) != (copy is None):
        raise ValueError("Supply a query alone or a selected ID and a new project directory")
    report = build_report(brief, project, media=media)
    if not report.get("visualGaps"):
        raise ValueError("No verified visual gap. No network request made.")
    gap = report["visualGaps"][0]
    width, height = report["timeline"]["size"]
    orientation = "portrait" if width < height else "landscape" if width > height else "square"
    if query is not None:
        timeline.string(query, 200, "public query")
        report["stockSearch"] = stock.search(query, orientation, limit=6)
        return report

    dest = Path(copy).expanduser().absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Choose a new directory")
    raw, root = _load(project)
    edit = timeline.validate(raw, root)
    track = edit.get("trackSettings", {}).get("0", {})
    if track.get("hidden") or (track.get("solo") and not any(c["track"] == 0 for c in edit["clips"])):
        raise ValueError("Enable base track visibility and clear inactive solo first")
    for clip, normalized in zip(raw["clips"], edit["clips"]):
        if "path" in normalized:
            clip["path"] = normalized["path"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        folder = Path(temp)/"edit"
        receipt = stock.download(video_id, folder/"stock")
        source = folder/"stock"/"clip.mp4"
        info = timeline.media_info(source)
        fps = edit["fps"]
        duration = min(gap["duration"], math.floor(info["duration"]*fps)/fps)
        if info["audio"] or not duration or receipt["id"] != video_id:
            raise ValueError("Expected the selected silent video with at least one full frame")
        ids = {c["id"] for c in edit["clips"]}
        name = next(f"pexels-{video_id}-{i}" for i in range(len(ids)+1) if f"pexels-{video_id}-{i}" not in ids)
        insert = dict(id=name, track=0, at=gap["at"], duration=duration, kind="video",
                      path=str(source), volume=0, fit="cover")
        raw["clips"].insert(0, insert)
        revised = build_report(brief, raw, media=media)
        if "assets" in revised["unmet"]:
            raise ValueError("Revised project failed validation")
        revised["stockAdded"] = dict(id=video_id, provider="Pexels", at=gap["at"],
                                     duration=duration, credit="stock/credit.json", silent=True)
        revised["assumptions"].append("User-selected Pexels insert fills a gap. Review its relevance before export.")
        insert["path"] = str(dest/"stock"/"clip.mp4")
        for filename, value in (("project.json", timeline.portable(raw, dest)), ("report.json", revised)):
            (folder/filename).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
                                         encoding="utf-8")
        folder.rename(dest)
    return revised


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--brief", required=True)
    parser.add_argument("--media", type=Path, nargs="+", help="Original input order for selection checks")
    parser.add_argument("--export", type=Path, help="Local finished video")
    parser.add_argument("--size", help="Expected WIDTHxHEIGHT")
    parser.add_argument("--format", choices=("mp4", "webm", "mov"))
    parser.add_argument("--allow-pexels", action="store_true", help="Allow the selected Pexels operation")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pexels-query", help="Search this public query only")
    group.add_argument("--pexels-id", type=int, help="Download this selected video into a new project")
    parser.add_argument("--copy", type=Path, help="New directory for --pexels-id")
    args = parser.parse_args()
    try:
        if args.allow_pexels or args.pexels_query is not None or args.pexels_id is not None or args.copy:
            if args.export or args.size or args.format:
                parser.error("Audit the export in a separate offline run")
            report = stock_for_gap(args.brief, args.project, allow_pexels=args.allow_pexels, media=args.media,
                                   query=args.pexels_query, video_id=args.pexels_id, copy=args.copy)
        else:
            report = build_report(args.brief, args.project, args.export, media=args.media,
                                  size=args.size, format=args.format)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
