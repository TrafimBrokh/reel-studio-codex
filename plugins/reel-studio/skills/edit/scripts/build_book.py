"""Write a private edit decision ledger for a full Reel Studio timeline."""
import argparse
import json
import os
from pathlib import Path
import sys
import unicodedata
from urllib.parse import quote

from karaoke import read_words
import project
from tracks import bus


def _read(path):
    path = Path(path).expanduser()
    if not path.is_file() or path.stat().st_size > 16 * 1024**2:
        raise ValueError("Choose a local JSON file up to 16 MiB")
    return json.loads(path.read_bytes())


def _plain(value):
    """Treat transcript, names and assembly fields as text even inside tables."""
    if isinstance(value, (dict, list)):
        raise ValueError("Expected plain text in assembly report")
    text = "".join(" " if unicodedata.category(c).startswith("C") else c for c in str(value))
    text = " ".join(text.split())
    for ch in "\\`*_[]<>|!#~":
        text = text.replace(ch, "\\" + ch)
    return text.replace("&", "&amp;").replace(":", "&#58;").replace("@", "&#64;")


def _label(value):
    """Keep local paths out of identifiers and source labels."""
    if isinstance(value, (dict, list)):
        raise ValueError("Expected a file name or identifier")
    return _plain(str(value).replace("\\", "/").rsplit("/", 1)[-1])


def _span(a, b):
    return f"{a:.3f}–{b:.3f}"


def _end(c):
    return round(c["at"] + c["duration"], 9)


def _parts(c, field):
    """Positive intervals of a piecewise-linear opacity or level envelope."""
    points = {0: c[field]}
    points.update({k["t"]: k[field] for k in c["keyframes"] if field in k})
    points.setdefault(c["duration"], points[max(points)])
    times = sorted(points)
    start = None
    for left, right in zip(times, times[1:]):
        if points[left] or points[right]:
            if start is None:
                start = left
        elif start is not None:
            yield round(c["at"] + start, 9), round(c["at"] + left, 9)
            start = None
    if start is not None:
        yield round(c["at"] + start, 9), _end(c)


def _gaps(ranges, total):
    cursor = 0
    for start, end in sorted(ranges):
        if start > cursor:
            yield cursor, start
        cursor = max(cursor, end)
    if cursor < total:
        yield cursor, total


def _assembly_report(path):
    if path is None:
        return {}
    path = Path(path).expanduser().resolve(strict=True)
    data = _read(path)
    if not isinstance(data, dict) or not data.keys() & {"cuts", "broll", "cues", "ending", "trims"}:
        raise ValueError("Expected auto-edit review.json or cutaway matches.json")
    # Compare source references lexically. No file named by the report is opened.
    for cut in data.get("cuts", []):
        if "file" in cut:
            cut["file"] = os.path.normpath(path.parent / cut["file"])
    return data


def _speech(clips, total, words, report):
    if words is not None:
        tokens = read_words(_read(words))
        if any(t["end"] > total + 1e-8 for t in tokens):
            raise ValueError("Use word intervals inside the edited timeline")
        return "Edited word timings", [(t["start"], t["end"], t["text"]) for t in tokens]
    captions = [(c["at"], _end(c), c["text"]) for c in clips if c.get("caption")]
    if captions:
        return "Caption intervals only. Individual word times unavailable", captions
    passages = []
    by_id = {c["id"]: c for c in clips}
    for cut in report.get("cuts", []):
        clip = by_id.get(cut.get("id"))
        if not clip or not cut.get("text") or clip["kind"] not in {"video", "audio"}:
            continue
        if cut.get("file", clip["path"]) != clip["path"] or cut.get("speed", 1) != clip["speed"]:
            continue
        if all(abs(clip[k] - cut[k]) < 1e-6 for k in ("at", "duration", "offset")):
            passages.append((clip["at"], _end(clip), cut["text"]))
    label = "Provisional assembly passages. Check wording after trims. Individual word times unavailable"
    return label, sorted(passages)


def _speech_rows(speech, overlays):
    # Half-open spans. A word ending at a cut belongs only to the earlier shot.
    cursor, active = 0, []
    for a, b, text in speech:
        # Match the grid precision used by _parts, including 1/30 s boundaries.
        a, b = round(a, 9), round(b, 9)
        if a == b:
            yield f"| {a:.3f} | {_plain(text)} | point cue · no measured duration |"
            continue
        while cursor < len(overlays) and overlays[cursor][0] < b:
            active.append(overlays[cursor])
            cursor += 1
        active = [item for item in active if item[1] > a]
        matches = [f"{_label(name)} {_span(max(start, a), min(end, b))}"
                   for start, end, name in active if start < b]
        yield f"| {_span(a, b)} | {_plain(text)} | {', '.join(matches) or '—'} |"


def _assembly(report):
    """Keep earlier search decisions separate from what was placed on the timeline."""
    cues = report.get("broll", report).get("cues", [])
    ending = report.get("ending")
    trims = report.get("trims", [])
    if cues or ending or trims:
        yield "## Assembly decisions"
        yield ""
        yield "Earlier choices. Check placements against the current stack below."
        yield ""
        for trim in trims:
            start = project.number(trim["start"], 0, 172800, "trim start")
            end = project.number(trim["end"], start, 172800, "trim end")
            yield f'- Trim · {_label(trim["file"])} · source {_span(start, end)} · {_plain(trim["reason"])}'
        for cue in cues:
            at = project.number(cue["at"], 0, 172800, "cue time")
            choice = cue.get("clip") or cue.get("skip") or "unresolved"
            scene = f' · scene {_label(cue["scene"])}' if cue.get("scene") is not None else ""
            if "wordAt" in cue:
                word = project.number(cue["wordAt"], 0, 172800, "word time")
                scene += f" · word {word:.3f} s · shift {at - word:+.3f} s"
            if cue.get("evidence") in ("filename", "visual"):
                scene += f' · {_plain(cue["evidence"])}'
            yield f'- {at:.3f} s · {_plain(cue.get("text", ""))} → {_label(choice)}{scene}'
        if ending:
            yield f'- Closing search · {_plain(ending.get("query", ""))} → {_plain(ending["status"])}'
        yield ""


def _stack(clips, sources):
    yield "## Track stack"
    yield ""
    yield "Listed by entry time. Higher tracks sit in front. File numbers distinguish equal basenames."
    yield ""
    yield "| Edit (s) | Track | Clip | Kind | File or copy | Source in–out (s) | Rate | Picture |"
    yield "|---|---|---|---|---|---|---|---|"
    for c in clips:
        kind = c["kind"]
        if kind == "text":
            source = _plain(c["text"])
        else:
            source = f'{sources[c["path"]]} · {_label(c["path"])}'
        retained, rate = "—", "—"
        if kind in {"video", "audio"}:
            retained = _span(c["offset"], c["offset"] + c["duration"] * c["speed"])
            rate = f'{c["speed"]:g}×'
        picture = "—"
        if kind != "audio":
            picture = f'{c["fit"]} {c["scale"]:g}×' if c["visible"] else "hidden"
            if c["keyframes"]:
                picture += f' · {len(c["keyframes"])} keys'
        if c.get("karaoke") or c.get("caption"):
            kind += " (caption)"
        yield (f'| {_span(c["at"], _end(c))} | {c["track"]} | {_label(c["id"])} | {kind} | '
               f'{source} | {retained} | {rate} | {picture} |')
    yield ""


def _audio(clips):
    yield "## Audio"
    yield ""
    yield "Post-mixer gain and clip-local changes. Listen for actual levels, sync and clean joins."
    yield ""
    audible = False
    for c in clips:
        if c["kind"] not in {"video", "audio"} or not project.media_info(Path(c["path"]))["audio"]:
            continue
        active = any(_parts(c, "volume"))
        audible |= active
        gain = f'{c["volume"]:g}×' if active else "muted"
        keys = [f'{k["t"]:.3f} s → {k["volume"]:g}×' for k in c["keyframes"] if "volume" in k]
        if keys:
            gain += " · " + ", ".join(keys)
        role = c.get("role", "source" if c["kind"] == "video" else "separate")
        yield (f'- {_span(c["at"], _end(c))} · {_label(c["id"])} ({role}) · {_label(c["path"])} · {gain} · '
               f'fade in/out {c["fadeIn"]:g}/{c["fadeOut"]:g} s')
    if not audible:
        yield "No active audio stream."
    yield ""


def _opening(clips, total, speech):
    yield "## Opening"
    yield ""
    if speech and speech[0][0] < 8:
        yield f"First timed cue · {speech[0][0]:.3f} s · {_plain(speech[0][2])}"
        yield ""
    has_picture = any(c["visible"] for c in clips)
    for start, stop in ((0, 3), (3, 8)):
        if start >= total or not has_picture:
            break
        end = min(total, stop)
        yield f"**{_span(start, end)} s**"
        yield ""
        for c in clips:
            for a, b in c["visible"]:
                if start < b and end > a:
                    copy = f' · caption plate · base y {c["y"]:.0%}' if c["karaoke"] else ""
                    if c["kind"] == "text":
                        copy = f' · {_plain(c["text"])} · base y {c["y"]:.0%}'
                    yield f'- {_span(max(a, start), min(b, end))} · T{c["track"]} · {_label(c["id"])}{copy}'
        yield ""
    if has_picture:
        yield "- [ ] Watch the first frame and opening on mute. Check the hook, face and text placement."
    else:
        yield "No picture layers. Listen for the opening line."
    yield ""


def _coverage(track, overlays, inserts, total):
    gaps = list(_gaps(((a, b) for a, b, _ in overlays), total))
    covered = total - sum(b-a for a, b in gaps)
    yield "## Picture coverage"
    yield ""
    if track is None:
        yield "No visible story picture. Check the intended background."
    else:
        yield (f"Inserts above T{track} · **{covered:.3f} / {total:.3f} s ({covered / total:.1%})**. "
               "Overlapping intervals count once. This measures scheduled picture layers, not pixel coverage.")
        yield ""
        if gaps:
            yield ("For each gap, keep the speaker where useful. Otherwise look for a matching shot, "
                   "then an authorised still or a short animation tied to the spoken point.")
            yield ""
            for a, b in gaps:
                yield f"- {_span(a, b)} · no insert ({b-a:.3f} s)"
        else:
            yield "No insert gaps. Check that the story picture still gets room."
        seen = set()
        for c in inserts:
            if c["path"] in seen:
                yield f'- {c["at"]:.3f} s · repeated insert source · {_label(c["path"])}'
            seen.add(c["path"])
    yield ""


def _ledger(raw, data, track, words, report):
    clips = sorted(bus(data)["clips"], key=lambda c: (c["at"], c["track"]))
    plates = {c["id"] for c in raw["clips"] if c.get("karaoke")}
    for c in clips:
        c["karaoke"] = c["id"] in plates
        c["visible"] = list(_parts(c, "opacity")) if c["kind"] != "audio" else []
    pictures = [c for c in clips if c["kind"] in {"video", "image"} and not c["karaoke"]]
    if track is None:
        track = min((c["track"] for c in pictures if c["visible"]), default=None)
    elif type(track) is not int or not any(c["track"] == track and c["visible"] for c in pictures):
        raise ValueError("Choose a visible story picture track")
    total = max(map(_end, clips))
    sources = {path: i for i, path in enumerate(dict.fromkeys(c["path"] for c in clips if "path" in c), 1)}
    speech_kind, speech = _speech(clips, total, words, report)
    inserts = [c for c in pictures if track is not None and c["track"] > track and c["visible"]]
    overlays = sorted((a, b, c["id"]) for c in inserts for a, b in c["visible"])
    yield "# Edit decisions · " + _plain(data["name"])
    yield ""
    yield (f'Full timeline · {total:.3f} s · {data["width"]} × {data["height"]} · '
           f'{data["fps"]} fps · media files {len(sources)}')
    yield ""
    yield from _opening(clips, total, speech)
    yield from _coverage(track, overlays, inserts, total)
    yield "## Speech and inserts"
    yield ""
    if speech:
        yield speech_kind + ". Times show the overlap with each insert in edited seconds."
        yield ""
        yield "| Edit (s) | Speech | Insert overlaps (s) |"
        yield "|---|---|---|"
        yield from _speech_rows(speech, overlays)
    else:
        yield "No timed words or caption intervals. Check the picture against the recording."
    yield ""
    yield from _assembly(report)
    yield from _stack(clips, sources)
    yield from _audio(clips)
    yield "## Wrap"
    yield ""
    final = [_label(c["id"]) for c in clips if any(b == total for _, b in c["visible"])]
    yield f'Picture approaching {total:.3f} s · {", ".join(final) or "background only"}'
    yield ""
    yield "- [ ] Check the payoff and last word, pause length, fades and any unintended tail."
    yield "- [ ] Verify asset rights and listen to the complete export before release."
    yield ""


def _links(root, source, evidence):
    """Link only files under this delivery. Never interpolate a supplied URL."""
    items = ["review.md", "review/review.html", "delivery.json", "export/build.md", "export/export.mp4"]
    if root.resolve()/"project.json" == source:
        items.insert(0, "project.json")
    else:
        items = []
    seen = set()
    paths = [(root/p, False) for p in items]
    paths.extend((Path(p).expanduser().absolute(), True) for p in evidence)
    for path, required in paths:
        base = root if path.is_relative_to(root) else root.resolve()
        if not path.is_relative_to(base):
            raise ValueError("Keep evidence within the ledger directory")
        relative = path.relative_to(base)
        target = base
        for part in relative.parts:
            target = target/part
            if part == ".." or target.is_symlink():
                break
        else:
            if path.is_file() and path.resolve().is_relative_to(root.resolve()):
                if relative not in seen:
                    seen.add(relative)
                    yield f"- [{_plain(relative)}](./{quote(relative.as_posix())})"
                continue
        if required:
            raise ValueError("Evidence must be a regular local file without symbolic links")


def write_book(project_path, out, *, track=None, words=None, assembly=None, evidence=()):
    """Validate the current project, recompute coverage and write a fresh Markdown file."""
    out = Path(out).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a fresh ledger path")
    source = Path(project_path).expanduser().resolve(strict=True)
    raw = _read(source)
    data = project.validate(raw, source.parent)
    report = _assembly_report(assembly)
    links = list(_links(out.parent, source, evidence))
    lines = []
    size = 0
    for line in _ledger(raw, data, track, words, report):
        size += len(line) + 1
        if size > 16 * 1024**2:
            raise ValueError("Too many overlapping layers for a readable ledger")
        lines.append(line)
    if links:
        lines.extend(["## Evidence", "", *links, ""])
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as file:
        file.write("\n".join(lines))
    return out


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("project_path", type=Path)
    parser.add_argument("--out", "-o", type=Path, required=True, help="Fresh build.md")
    parser.add_argument("--track", type=int, choices=range(32), metavar="N", help="Story picture track")
    parser.add_argument("--words", type=Path, help="Timed words JSON in edited seconds")
    parser.add_argument("--assembly", type=Path, help="Optional review.json or matches.json")
    parser.add_argument("--evidence", action="append", default=[], type=Path,
                        help="Existing local file below the output directory, repeatable")
    return write_book(**vars(parser.parse_args(argv)))


if __name__ == "__main__":
    try:
        print(cli())
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError) as error:
        print(f"Build ledger failed: {error}", file=sys.stderr)
        sys.exit(1)
