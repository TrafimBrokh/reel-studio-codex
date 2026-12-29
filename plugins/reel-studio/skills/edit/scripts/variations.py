"""Build automatic recuts or manual A/B timelines with alternate takes and titles."""
import argparse
import copy
import itertools
import json
import math
import os
import random
import tempfile
from pathlib import Path

from project import BOUNDS, frames, media_info, snap_clip, validate


def _unique(clips, stem):
    ids = {c["id"] for c in clips}
    return next(name for name in (f"{stem}-{i}" for i in itertools.count(1)) if name not in ids)


def _end_frame(clips, fps):
    return max((round(c["at"] * fps) + round(c["duration"] * fps) for c in clips), default=0)


def _variation(base, spec, root, seconds):
    fields = {"name", "hook", "ending", "replace", "remove", "intro", "outro"}
    if not isinstance(spec, dict) or set(spec) - fields:
        raise ValueError(f"Expected a variation with fields from {sorted(fields)}")
    if not isinstance(spec.get("name"), str) or not spec["name"].strip():
        raise ValueError("Each variation needs a name")
    data = copy.deepcopy(base)
    data["name"] = spec["name"].strip()
    fps = data.get("fps", 30)
    clips = data["clips"]
    remove, replace = spec.get("remove", []), spec.get("replace", {})
    if not isinstance(remove, list) or not isinstance(replace, dict):
        raise ValueError("Use an ID list for remove and a text map for replace")
    if set(remove) - {c["id"] for c in clips}:
        raise ValueError("Unknown clip ID in remove")
    clips[:] = [c for c in clips if c["id"] not in remove]
    if set(replace) - {c["id"] for c in clips if c["kind"] == "text"}:
        raise ValueError("Only retained text clips can be replaced")
    for clip in clips:
        if clip["id"] in replace:
            clip["text"] = replace[clip["id"]]

    for role in ("intro", "outro"):
        if role not in spec:
            continue
        path = root / spec[role]
        info = media_info(path)
        if info["kind"] not in ("video", "image"):
            raise ValueError("Use a video or image for an intro or outro")
        frames = max(1, round((info["duration"] if info["kind"] == "video" else seconds) * fps))
        at = 0 if role == "intro" else _end_frame(clips, fps)
        if role == "intro":
            for clip in clips:
                clip["at"] = (round(clip["at"] * fps) + frames) / fps
            for marker in data.get("markers", []):
                if isinstance(marker, dict) and "at" in marker:
                    marker["at"] += frames / fps
        clips.append(dict(id=_unique(clips, role), kind=info["kind"], track=0, fit="contain",
                          at=at / fps, duration=frames / fps, path=str(path)))

    titles = [role for role in ("hook", "ending") if role in spec]
    total = _end_frame(clips, fps)
    if titles:
        frames = min(max(1, round(seconds * fps)), total // len(titles))
        if frames == 0:
            raise ValueError("Need at least one frame per title")
        track = min(31, max(c["track"] for c in clips) + 1)
        size = round(min(data.get("width", 1080), data.get("height", 1920)) * .07)
        for role in titles:
            start = 0 if role == "hook" else total - frames
            clips.append(dict(id=_unique(clips, role), kind="text", text=spec[role], track=track,
                              at=start / fps, duration=frames / fps, fontSize=size,
                              y=.23 if role == "hook" else .45))
    return data


# Keep the plan on the same integer frame grid as the renderer. A section is
# always taken from the whole timeline, including captions and separate sound.
def _sections(clips, track, fps):
    total = max(end for _, _, end in clips)
    pictures = [(start, end) for clip, start, end in clips
                if clip["kind"] in ("image", "video") and clip["track"] == track]
    first = min(start for start, _ in pictures)
    last = max(end for _, end in pictures)
    cuts = {start for start, _ in pictures} - {first}
    # A single take can still yield a teaser. Prefer shot boundaries whenever
    # available and avoid cutting through caption cues, even overlapping ones.
    if not cuts:
        parts = min(12, max(1, round((last-first) / (fps * 1.8))))
        cuts.update(first + round(i * (last-first) / parts) for i in range(1, parts))
    cues = sorted((start, end) for c, start, end in clips if c.get("caption"))
    edges = [0]
    index = protected = 0
    for cut in sorted(cuts):
        while index < len(cues) and cues[index][0] < max(cut, protected):
            protected = max(protected, cues[index][1])
            index += 1
        edge = max(cut, protected)
        if min(edge - edges[-1], last - edge) >= fps * .35:
            edges.append(edge)
    edges.append(total)
    # Bound fragmentation of long continuous layers such as a voice track.
    if len(edges) > 17:
        edges = [edges[round(i * (len(edges)-1) / 16)] for i in range(17)]
    # A cue can end in a gap. Attach any empty section to its neighbour.
    edges = [edges[0]] + [b for a, b in zip(edges, edges[1:])
                          if any(start < b and end > a for start, end in pictures)]
    return list(zip(edges, edges[1:]))


def _plan(shots, style, take, tempo, rng):
    n = len(shots)
    if style == "Payoff first":
        shots = shots[-1:] + shots[:-1]
    elif style == "Highlights":
        shots = shots[take % 2::2] or shots[-1:]
        if take >= 2:
            shots = shots[::-1]
    elif style == "Teaser":
        # Pick an interior shot to lead, then return to the opening.
        lead = rng.randrange(1, n-1) if n > 2 else n-1
        shots = [shots[i] for i in dict.fromkeys((lead, 0, n-1))]
    elif style == "Bookends":
        shots = [shots[0]] + (shots[-1:] if n > 1 else [])
    else:
        # Accelerate gradually from the first shot to the last.
        rates = [tempo * (.9 + .2*i / (n-1)) for i in range(n)] if n > 1 else [tempo]
        return [(a, b, rate) for (a, b), rate in zip(shots, rates)]
    # Coalesce uninterrupted runs so continuous audio gets one decoder.
    spans = []
    for a, b in shots:
        if spans and spans[-1][1] == a:
            a = spans.pop()[0]
        spans.append((a, b, tempo))
    return spans


def _slice(clip, left, right, length, fps):
    """Retain the same source interval, including interpolated audio and visual keys."""
    item = copy.deepcopy(clip)
    speed = clip.get("speed", 1)
    stretch = length / (right - left)
    duration = length / fps
    if clip["kind"] in ("audio", "video"):
        item.update(offset=clip.get("offset", 0) + left * speed / fps, speed=speed / stretch)
    for field, trimmed in (("fadeIn", left), ("fadeOut", round(clip["duration"]*fps)-right)):
        if field in clip:
            item[field] = min(duration, max(0, clip[field] - trimmed / fps) * stretch)
    if clip.get("keyframes"):
        from compositor import _value
        # The project schema includes volume, which the visual compositor omits.
        curves = {}
        for key in clip["keyframes"]:
            for field, value in key.items():
                if field in BOUNDS:
                    initial = clip.get(field, BOUNDS[field][0])
                    curves.setdefault(field, {0: initial})[min(key["t"], clip["duration"])] = value
        keys = [dict(key, t=(key["t"] - left / fps)*stretch)
                for key in item["keyframes"] if left / fps < key["t"] < right / fps]
        start, end = {"t": 0}, {"t": duration}
        for field, samples in curves.items():
            curve = sorted(samples), samples
            start[field] = _value(curve, left / fps)
            end[field] = _value(curve, right / fps)
        item["keyframes"] = [start, *sorted(keys, key=lambda k: k["t"]), end]
    item["duration"] = duration
    return item


def _recut(base, clips, plan, fps):
    # Reuse IDs for the first retained piece. Reserve even skipped IDs to
    # prevent a fragment accidentally inheriting another clip's identity.
    reserved = {c["id"] for c, _, _ in clips}
    used = set()
    data = copy.deepcopy({k: v for k, v in base.items() if k not in ("clips", "markers")})
    data["clips"] = []
    if "markers" in base:
        data["markers"] = []
    position = 0
    total = max(end for _, _, end in clips)
    for a, b, tempo in plan:
        active = [(c, start, max(start, a), min(end, b)) for c, start, end in clips
                  if start < b and end > a]
        if not active:
            continue
        length = max(1, round((b-a) / tempo))

        def mapped(frame):
            return round((frame-a) * length / (b-a))

        # A one-frame element must never vanish. If rounding would exceed
        # source speed limits, preserve the section at the original rate.
        for c, start, lo, hi in active:
            size = mapped(hi) - mapped(lo)
            if size < 1 or (c["kind"] in ("audio", "video")
                            and not .25 <= c.get("speed", 1) / (size / (hi-lo)) <= 4):
                length = b - a
                break
        for c, start, lo, hi in active:
            item = _slice(c, lo-start, hi-start, mapped(hi) - mapped(lo), fps)
            item["at"] = (position + mapped(lo)) / fps
            if item["id"] in used:
                stem = item["id"][:120]
                item["id"] = next(f"{stem}-{i}" for i in itertools.count(2)
                                  if f"{stem}-{i}" not in reserved and f"{stem}-{i}" not in used)
            used.add(item["id"])
            data["clips"].append(item)
        for marker in base.get("markers", []):
            frame = round(frames(marker["at"], fps)*fps)
            if a <= frame < b or frame == b == total:
                data["markers"].append(dict(copy.deepcopy(marker), at=(position+mapped(frame))/fps))
        position += length
    # A soloed track can be entirely cut. Keep the remaining tracks silent
    # in that case, as they were in the source mix.
    settings = data.get("trackSettings", {})
    solo = {k for k, v in settings.items() if v.get("solo")}
    remaining = {str(c["track"]) for c in data["clips"]}
    if solo.intersection(str(c["track"]) for c in base["clips"]) and not solo & remaining:
        for track in sorted(remaining):
            settings.setdefault(track, {})["mute"] = True
    return data


def automatic(project, count=20, seed=0):
    """Return independent edits of an already checked project, keeping its media paths."""
    if type(count) is not int or not 1 <= count <= 20 or type(seed) is not int:
        raise ValueError("Choose 1 to 20 automatic edits and an integer seed")
    fps = project.get("fps", 30)
    clips = []
    tracks = []
    for clip in project["clips"]:
        start, duration = snap_clip(clip, fps)
        clips.append((dict(clip, duration=duration), round(start*fps), round((start+duration)*fps)))
        settings = project.get("trackSettings", {}).get(str(clip["track"]), {})
        if clip["kind"] in ("image", "video") and not settings.get("hidden"):
            tracks.append(clip["track"])
    if not tracks:
        raise ValueError("Automatic edits need a visible video or image track")
    track = min(tracks)
    shots = _sections(clips, track, fps)
    rng = random.Random(seed)
    styles = ["Build", "Payoff first", "Highlights", "Teaser", "Bookends"]
    ratios = [(9, 16), (1, 1), (16, 9), (4, 5), (4, 3)]
    looks = ["vivid", "warm", "cool", "mono"]
    rng.shuffle(looks)
    rng.shuffle(ratios)
    short = min(project.get("width", 1080), project.get("height", 1920))
    edits = []
    for i in range(count):
        batch, index = divmod(i, len(styles))
        style = styles[index]
        take = (batch + index + 1) % 4
        tempo = .92 + .10*take + .02*index
        plan = _plan(shots, style, take, tempo, rng)
        data = _recut(project, clips, plan, fps)
        # Each batch of five uses all five canvas ratios. Rotate their
        # assignment so a structure can be compared on several platforms.
        ratio = (index + batch) % len(ratios)
        w, h = ratios[ratio]
        unit = min(4096 / max(w, h), short / min(w, h))
        data["width"], data["height"] = (2 * round(x * unit / 2) for x in (w, h))
        look = looks[(ratio + batch) % len(looks)]
        for clip in data["clips"]:
            if clip["track"] == track and clip["kind"] in ("image", "video"):
                if clip.get("effect") != "blur":
                    clip["effect"] = look
            if clip["kind"] == "text":
                scale = min(data["width"], data["height"]) / short
                clip["fontSize"] = max(1, min(1200, round(clip.get("fontSize", 64)*scale)))
        data["name"] = f"{i+1:02} {style} · {w}×{h} · {look}"
        edits.append(data)
    return edits


def build_auto(project, out, count=20, seed=0):
    return _write(project, out, lambda base, root: automatic(base, count, seed))


def build(project, specs, out, seconds=2.0):
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Use a positive title duration")
    if not isinstance(specs, list) or not specs:
        raise ValueError("Supply at least one variation")
    return _write(project, out, lambda base, root: (
        _variation(base, spec, root, seconds) for spec in specs))


def _write(project, out, generate):
    """Create a fresh folder atomically. Names are display labels, never filenames."""
    project = Path(project).expanduser().resolve(strict=True)
    root = project.parent
    out = Path(out).expanduser()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a new variations folder")
    base = json.loads(project.read_bytes())
    validate(base, root, allow_empty=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out = out.parent.resolve() / out.name
    manifest, names = [], set()
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)/"variations"
        folder.mkdir()
        for index, data in enumerate(generate(base, root), start=1):
            validate(data, root)
            if data["name"] in names:
                raise ValueError("Use a distinct name per variation")
            names.add(data["name"])
            for clip in data["clips"]:
                if clip.get("path"):
                    clip["path"] = os.path.relpath(root / clip["path"], out)
            filename = f"{index:02}.json"
            (folder/filename).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n",
                                         encoding="utf-8")
            fps = data.get("fps", 30)
            manifest.append(dict(name=data["name"], project=filename,
                                 seconds=_end_frame(data["clips"], fps) / fps))
        (folder/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n",
                                           encoding="utf-8")
        folder.rename(out)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", "-o", type=Path, required=True, help="New folder for all options")
    parser.add_argument("--auto", type=int, metavar="N", help="Generate 1 to 20 automatic edits")
    parser.add_argument("--seed", type=int, default=0, help="Repeatable automatic edit selection")
    parser.add_argument("--spec", type=Path, help="JSON array with named alternatives")
    parser.add_argument("--hook", action="append", help="Opening title, repeat for more variations")
    parser.add_argument("--ending", action="append", help="Closing title, repeat for more variations")
    parser.add_argument("--seconds", type=float, default=2.0, help="Title and still card length")
    args = parser.parse_args()
    if sum((bool(args.spec), bool(args.hook or args.ending), args.auto is not None)) != 1:
        parser.error("Choose --auto, --spec or one or more --hook / --ending options")
    try:
        if args.auto is not None:
            rows = build_auto(args.project, args.out, args.auto, args.seed)
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return
        if args.spec:
            specs = json.loads(args.spec.read_bytes())
        else:
            specs = []
            for hook, ending in itertools.product(args.hook or [None], args.ending or [None]):
                spec = {"name": f"Variation {len(specs)+1:02}"}
                if hook is not None:
                    spec["hook"] = hook
                if ending is not None:
                    spec["ending"] = ending
                specs.append(spec)
        print(json.dumps(build(args.project, specs, args.out, args.seconds), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
