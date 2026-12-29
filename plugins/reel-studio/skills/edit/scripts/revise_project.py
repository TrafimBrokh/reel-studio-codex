"""Apply the same offline RU/EN revision to selected existing v2 projects."""
import argparse
import copy
import functools
import json
import re
import tempfile
from pathlib import Path

import project
import stylematch
import variations
from reel import local, run

VISUAL = ("video", "image")
QUOTED = r'"[^"\n]*"|«[^»\n]*»|“[^”\n]*”'
LOOKS = {"warm": "warm", "теплее": "warm", "cool": "cool", "холоднее": "cool",
         "mono": "mono", "ч/б": "mono", "vivid": "vivid", "ярче": "vivid",
         "none": "none", "нет": "none"}


def _sources(edit, media, refs, allowed):
    """Check all names against trusted session paths before starting any decoder."""
    if len(media) > 200 or len(refs) > 5:
        raise ValueError("Supply at most 200 new media files and five references")
    old = set()
    for clip in edit["clips"]:
        if clip["kind"] == "text":
            if "path" in clip:
                raise ValueError("Text cannot contain a media path")
            continue
        old.add(Path(project.string(clip["path"], 4096, "path")))
    new, examples = set(map(Path, media)), set(map(Path, refs))
    if len(examples) != len(refs) or examples & (old | new):
        raise ValueError("Choose distinct references separate from timeline media")
    paths = old | new | examples
    if allowed is not None and not paths.issubset(map(Path, allowed)):
        raise ValueError("Use only selected uploads")
    for path in paths:
        if (not path.is_absolute() or ".." in path.parts or path.is_symlink()
                or path.parent.is_symlink() or not path.is_file() or path.resolve() != path):
            raise ValueError("Use regular files with canonical absolute paths")


@functools.lru_cache(maxsize=256)
def _sample(path, modified, size):
    info = project.media_info(path)
    if info["kind"] not in VISUAL:
        raise ValueError("Use video or still references")
    # A single frame can span the whole movie. An accurate midpoint seek
    # then succeeds without producing a frame, so retry from the beginning.
    seeks = [["-ss", str(info["duration"] / 2)], []] if info["kind"] == "video" else [[]]
    with tempfile.TemporaryDirectory() as folder:
        frame = Path(folder) / "frame.png"
        for seek in seeks:
            run(["ffmpeg", "-v", "error", "-nostdin", "-n", "-protocol_whitelist", "file",
                 "-format_whitelist", "mov,matroska,webm,avi,mpeg,mpegts,mpegvideo,"
                 "image2,png_pipe,jpeg_pipe,webp_pipe,tiff_pipe,bmp_pipe", *seek,
                 "-i", str(path), "-map", "0:V:0", "-frames:v", "1",
                 "-vf", "scale=96:96", "-threads", "1", str(frame)])
            if frame.is_file():
                return stylematch.color_stats(frame)
        raise ValueError("Could not sample a picture")


def _stats(source):
    path = Path(source)
    stat = path.stat()
    return _sample(path, stat.st_mtime_ns, stat.st_size)


def _pictures(edit):
    clips = [c for c in edit["clips"] if c["kind"] in VISUAL and c.get("effect") != "blur"]
    if not clips:
        raise ValueError("Need a picture layer without blur")
    return clips


def match_reference(edit, refs, *, allowed_sources=None):
    """Apply a measured look in place. Pass pre-authorized local paths or an allowlist."""
    if not refs:
        raise ValueError("Supply one to five references")
    _sources(edit, (), refs, allowed_sources)
    samples = [_stats(p) for p in refs]
    target = {key: sum(s[key] for s in samples) / len(samples) for key in samples[0]}
    pictures = _pictures(edit)
    looks = [stylematch.look(target, _stats(c["path"])) for c in pictures]
    for clip, look in zip(pictures, looks):
        clip["effect"] = look


def _commands(text):
    """Separate commands only outside literal title and search strings."""
    project.string(text, 2000, "instruction").encode("utf-8")
    start = 0
    parts = []
    for match in re.finditer(QUOTED + r"|[;\n]", text):
        if match[0] in (";", "\n"):
            parts.append(text[start:match.start()])
            start = match.end()
    parts.append(text[start:])
    parts = [s.strip().rstrip(".!").strip() for s in parts if s.strip()]
    if not 1 <= len(parts) <= 16:
        raise ValueError("Use 1 to 16 instructions separated by semicolons or newlines")
    return parts


def _title(edit, role, text, *, prefer_variant=False):
    text = project.string(text.strip(), 200, "title")
    clips = edit["clips"]
    alias = "hook" if role == "title" else "ending"
    target = next((c for c in clips if c["id"] == role), None)
    if prefer_variant or target is None:
        # Manual variants add a numbered overlay above the base edit.
        candidates = [c for c in clips if c["kind"] == "text" and not c.get("caption")
                      and re.fullmatch(alias + r"-[1-9][0-9]*", c["id"])]
        if candidates:
            target = max(candidates, key=lambda c: c["track"])
    if target is not None:
        if target["kind"] != "text" or target.get("caption"):
            raise ValueError("This title ID belongs to another layer")
        # A recut reuses the first ID and numbers further pieces from 2.
        original = target["text"]
        pieces = re.compile(re.escape(target["id"]) + r"(?:-(?:[2-9]|[1-9][0-9]+))*")
        for clip in clips:
            if (clip["kind"] == "text" and not clip.get("caption") and clip["track"] == target["track"]
                    and clip["text"] == original and pieces.fullmatch(clip["id"])):
                clip["text"] = text
        return
    fps = edit.get("fps", 30)
    total = variations._end_frame(clips, fps)
    span = min(total, round(2.5 * fps))
    track = max(c["track"] for c in clips)
    if track < 31:
        track += 1
    if edit.get("trackSettings", {}).get(str(track), {}).get("hidden"):
        raise ValueError("Enable the top track for the new title")
    size = min(edit.get("width", 1080), edit.get("height", 1920))
    opening = role == "title"
    clips.append(dict(id=role, kind="text", track=track, text=text,
                      at=0 if opening else (total-span)/fps, duration=span/fps,
                      fontSize=max(1, round(.075*size)), y=.26 if opening else .59))


def _trim(edit, seconds):
    fps = edit.get("fps", 30)
    stop = round(project.frames(seconds, fps) * fps)
    if not 1 <= stop <= variations._end_frame(edit["clips"], fps):
        raise ValueError("Choose an end within the current edit")
    spans = [(c, round(c["at"] * fps), round((c["at"] + c["duration"]) * fps))
             for c in edit["clips"]]
    if not any(a < stop <= b for _, a, b in spans):
        raise ValueError("End on a clip, outside timeline gaps")
    return variations._recut(edit, spans, [(0, stop, 1)], fps)


def _add(edit, media, replace=None):
    if not media:
        raise ValueError("Supply new media for this instruction")
    fps = edit.get("fps", 30)
    clips = edit["clips"]
    sources = [(p, project.media_info(p)) for p in media]
    if replace is not None:
        shots = sorted(_pictures(edit), key=lambda c: (c["at"], c["track"]))
        if len(media) != 1 or sources[0][1]["kind"] not in VISUAL or not 1 <= replace <= len(shots):
            raise ValueError("Select one existing shot and one new video or image")
        shots[replace-1].update(path=str(media[0]), kind=sources[0][1]["kind"], offset=0)
        return
    end = variations._end_frame(clips, fps)
    for path, info in sources:
        if info["kind"] in VISUAL:
            length = round(project.frames(info["duration"], fps) * fps)
            clips.append(dict(id=variations._unique(clips, "added"), path=str(path),
                              kind=info["kind"], track=0, at=end/fps, duration=length/fps))
            end += length
    position = 0
    for path, info in sources:
        if info["kind"] == "audio":
            length = min(end-position, round(project.frames(info["duration"], fps) * fps))
            if length < 1:
                raise ValueError("No timeline space left for this soundtrack")
            clips.append(dict(id=variations._unique(clips, "sound"), path=str(path),
                              kind="audio", track=1, at=position/fps, duration=length/fps, volume=.25))
            position += length


def _level(edit, level):
    project.number(level, 0, 2, "volume")
    for clip in edit["clips"]:
        if clip["kind"] in ("audio", "video"):
            clip["volume"] = level
            for key in clip.get("keyframes", []):
                if "volume" in key:
                    key["volume"] = level


def revise(edit, instruction, *, media=(), references=(), allowed_sources):
    """Return a checked, independent edit. Only callers supply trusted source paths."""
    commands = _commands(instruction)
    if allowed_sources is None:
        raise ValueError("Supply the allowed source paths")
    _sources(edit, media, references, allowed_sources)
    checked = project.validate(edit, Path.cwd())
    edit = copy.deepcopy(edit)
    for raw, clip in zip(edit["clips"], checked["clips"]):
        raw.update(at=clip["at"], duration=clip["duration"])
    for command in commands:
        def match(pattern):
            return re.fullmatch(pattern, command, re.I)

        title = match(r"(?:set |change |replace |add |добавь |поменяй |замени )?(?:the )?"
                      r"(title|hook|cta|outro|заголовок|хук|финал|призыв)"
                      rf"(?: to| на)?\s*[:=]?\s*({QUOTED})")
        change = match(rf"(?:replace|замени)(?: text| текст)? +({QUOTED}) +(?:with|на) +({QUOTED})")
        if title:
            label = title[1].lower()
            ending = label in ("cta", "outro", "финал", "призыв")
            _title(edit, "cta" if ending else "title", title[2][1:-1],
                   prefer_variant=label in ("hook", "хук", "outro", "финал"))
        elif change:
            old, new = (project.string(s[1:-1], 2000, "text") for s in change.groups())
            hits = [c for c in edit["clips"] if c["kind"] == "text" and old in c["text"]]
            if not hits:
                raise ValueError("Text not found in this edit")
            for c in hits:
                c["text"] = project.string(c["text"].replace(old, new), 2000, "text")
        elif match(r"(?:remove|delete|убери|удали) (?:subtitles|captions|субтитры)"):
            edit["clips"] = [c for c in edit["clips"] if not c.get("caption")]
        elif trim := match(r"(?:trim to|shorten to|обрежь до|сократи до) +"
                           r"(\d{1,5}(?:[.,]\d{1,6})?)\s*(?:s|seconds?|с|сек|секунд[аы]?)"):
            edit = _trim(edit, float(trim[1].replace(",", ".")))
        elif match(r"mute(?: all| audio)?|без звука|выключи звук|отключи звук|убери звук"):
            _level(edit, 0)
        elif level := match(r"(?:volume|громкость)\s*(\d{1,3})\s*%"):
            _level(edit, int(level[1])/100)
        elif look := match(r"(?:effect |эффект |сделай )?(" + "|".join(LOOKS) + ")"):
            for c in _pictures(edit):
                c["effect"] = LOOKS[look[1].lower()]
        elif match(r"(?:append|add|добавь) (?:media|footage|video|audio|медиа|видео|аудио|фото)"
                   r"(?: at the end| в конец)?"):
            _add(edit, media)
            media = ()
        elif swap := match(r"(?:replace (?:clip|shot)|замени (?:клип|кадр)) #?(\d{1,4})"):
            _add(edit, media, int(swap[1]))
            media = ()
        elif match(r"match (?:the )?references?|цвет как в референсе|примени референс"):
            match_reference(edit, references, allowed_sources=allowed_sources)
            references = ()
        else:
            raise ValueError("Unknown instruction. Try title \"Hello\", append media, mute or trim to 2s")
    if media or references:
        raise ValueError("Specify how to use all new media and references")
    project.validate(edit, Path.cwd())
    return edit


def revise_many(projects, selected, instruction, **options):
    """Build all versions in memory before returning anything to the caller."""
    if (not isinstance(selected, (tuple, list)) or not 1 <= len(selected) <= 20
            or any(not isinstance(i, str) or i not in projects for i in selected)
            or len(set(selected)) != len(selected)):
        raise ValueError("Select one to twenty distinct known version IDs")
    return {i: revise(projects[i], instruction, **options) for i in selected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path, help="Trusted local v2 projects")
    parser.add_argument("--instruction", required=True)
    parser.add_argument("--media", type=Path, action="append", default=[])
    parser.add_argument("--reference", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, required=True, help="New folder for all revised copies")
    args = parser.parse_args()
    try:
        out = args.out.expanduser()
        if out.exists() or out.is_symlink():
            raise ValueError("Choose a new folder")
        media, refs = [list(map(local, paths)) for paths in (args.media, args.reference)]
        allowed = set(media + refs)
        projects = {}
        for file in map(local, args.projects):
            if file.suffix.lower() != ".json" or file.name in projects:
                raise ValueError("Choose distinct JSON filenames")
            edit = json.loads(file.read_bytes())
            for clip in edit["clips"]:
                if clip["kind"] != "text":
                    path = local(file.parent / clip["path"])
                    allowed.add(path)
                    clip["path"] = str(path)
            projects[file.name] = edit
        results = revise_many(projects, list(projects), args.instruction, media=media,
                              references=refs, allowed_sources=allowed)
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            stage = Path(tmp) / "revisions"
            stage.mkdir()
            for name, result in results.items():
                data = json.dumps(project.portable(result, out), ensure_ascii=False,
                                  allow_nan=False, indent=2)
                with (stage / name).open("x", encoding="utf-8") as handle:
                    handle.write(data + "\n")
            stage.rename(out)
        print(out.resolve())
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
