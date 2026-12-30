"""Rank clean frames and render three editable portrait covers, entirely offline."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

from brandkit import PALETTES
from cover_design import render
from cover_preview import preview
from cover_score import score
import local_fonts
from producer_frames import _INPUT, _timestamps
from project import color, media_info, number, string
from reel import FF, local
from tracks import clean_states

STYLES = ("editorial", "bold", "minimal")
SIZE = (1080, 1920)


def read(path):
    path = local(path)
    if path.stat().st_size > 4 * 1024**2:
        raise ValueError("JSON file too large")
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def raw_input(path, clip_id):
    path = local(path)
    if path.suffix.lower() != ".json":
        if clip_id:
            raise ValueError("--clip requires a project")
        return path, {}
    project = read(path)
    tracks = clean_states(project)
    clips = sorted((c for c in project["clips"] if c.get("opacity", 1) and
                    not tracks.get(str(c.get("track", 0)), {}).get("hidden")),
                   key=lambda c: (c.get("at", 0), c.get("track", 0)))
    video = next((c for c in clips if c["kind"] == "video" and
                  (clip_id is None or c.get("id") == clip_id)), None)
    if not video:
        raise ValueError("Choose a visible video clip")
    title = next((c for c in clips if c["kind"] == "text" and not c.get("caption")), {})
    defaults = dict(title=title.get("text") or project.get("name"),
                    font=title.get("titleStyle"), accent=title.get("color", "#FBD85C"))
    return local(path.parent / video["path"]), defaults


def faces(frames, disabled):
    empty = [None] * len(frames)
    if disabled:
        return empty, "disabled"
    swift = shutil.which("swift") if sys.platform == "darwin" else None
    if swift:
        try:
            result = subprocess.run([swift, Path(__file__).with_name("cover_vision.swift"), *frames],
                                    timeout=90, capture_output=True, check=True)
            data = json.loads(result.stdout)
            if isinstance(data, list) and len(data) == len(frames):
                return data, "vision"
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return empty, "unavailable"


def extract(video, folder, indices):
    # Select decoded frame numbers, even on variable frame rate recordings.
    pick = "+".join(f"eq(n,{n})" for n in indices)
    vf = (f"select='{pick}',crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',"
          "scale=1080:1920:flags=lanczos,setsar=1")
    cmd = FF + ["-xerror", "-filter_threads", "1", *_INPUT, "-i", str(video),
                "-map", "0:V:0", "-an", "-map_metadata", "-1", "-vf", vf,
                "-vsync", "0", "-frames:v", str(len(indices)), "-threads", "2",
                "-pix_fmt", "rgb24", "-compression_level", "1", "frame-%02d.png"]
    result = subprocess.run(cmd, cwd=folder, timeout=300, capture_output=True)
    frames = [folder / f"frame-{n+1:02d}.png" for n in range(len(indices))]
    if result.returncode or not all(p.is_file() for p in frames):
        raise ValueError("Could not extract all cover candidates")
    return frames


def select(video, args, folder, stage):
    if video.suffix.lower() not in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
        raise ValueError("Choose a local MP4, MOV, M4V, WebM or MKV")
    info = media_info(video)
    duration = info["duration"]
    if not (.001 <= duration <= 1800 and all(16 <= info[k] <= 8192 for k in ("width", "height"))):
        raise ValueError("Choose a video up to 30 minutes with sides of 16 to 8192 pixels")
    if args.at is not None and not 0 <= args.at < duration:
        raise ValueError("--at must be within the raw video")
    times = _timestamps(video)
    count = min(args.samples, len(times))
    indices = [int((i + .5) * len(times) / count) for i in range(count)]
    if args.at is not None:
        indices = [bisect_right(times, args.at) - 1]
    frames = extract(video, folder, indices)
    detections, vision = faces(frames, args.no_vision)
    cols = min(4, len(frames))
    sheet = Image.new("RGB", (cols * 216, ((len(frames)+cols-1)//cols) * 432), "#141518")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(local_fonts.resolve(dict(family="Arial", bold=True)), 18)
    ranking, thumbnails = [], {}
    for i, (frame, idx, face) in enumerate(zip(frames, indices, detections)):
        with Image.open(frame) as photo:
            thumb = photo.resize((360, 640), Image.Resampling.LANCZOS)
        metrics = score(thumb, face)
        thumbnails[i+1] = thumb.resize((9, 16), Image.Resampling.BOX).tobytes()
        ranking.append(dict(at=times[idx], index=idx, candidate=i+1, **metrics))
        x, y = (i % cols)*216, (i // cols)*432
        sheet.paste(thumb.resize((216, 384), Image.Resampling.LANCZOS), (x, y))
        label = f"{i+1:02}   {times[idx]:.3f}s   {metrics['score']:.1f}"
        draw.text((x+10, y+397), label, font=font, fill="white")
    sheet.save(stage/"candidates.jpg", quality=92)
    ranking.sort(key=lambda r: -r["score"])
    # Skip near-duplicates even when the same scene recurs later in the clip.
    choices = []
    for row in ranking:
        if row["score"] < .85 * ranking[0]["score"] or len(choices) == len(STYLES):
            break
        pixels = thumbnails[row["candidate"]]
        if all(abs(row["at"] - c["at"]) >= duration / 6 and
               sum(abs(a-b) for a, b in zip(pixels, thumbnails[c["candidate"]])) >= 10 * len(pixels)
               for c in choices):
            choices.append(row)
    variants = []
    for i, style in enumerate(STYLES):
        chosen = choices[i % len(choices)]
        j = chosen["candidate"] - 1
        face = detections[j]
        variants.append(dict(style=style, frame=frames[j].name, at=chosen["at"],
                             box=face["box"] if face else None))
    return variants, dict(vision=vision, ranking=ranking, video=video.name,
                          requestedAt=args.at, candidates="candidates.jpg")


def artwork(args, source):
    title = string(args.title if args.title is not None else source.get("title"), 72, "title")
    series = args.series if args.series is not None else source.get("series", "")
    if series != "":
        series = string(series, 32, "series")
    accent = source.get("accent", "#FBD85C")
    if args.brand:
        kit = PALETTES.get(args.brand)
        if kit is None:
            kit = read(args.brand)
            if kit.get("brandVersion") != 1:
                raise ValueError("Expected a v1 brand kit or a built-in palette")
        accent = kit["accent"]
    font = source.get("font")
    if args.font:
        font = dict(family=args.font, bold=True)
    if font is not None:
        font = local_fonts.clean(font)
    return dict(title=title, series=series, accent=color(args.accent or accent), font=font)


def compose(stage, folder, variants, art, report):
    if not isinstance(variants, list) or not 1 <= len(variants) <= len(STYLES):
        raise ValueError("Expected one to three variants")
    entries, images, outputs = [], [], []
    font = local_fonts.resolve(art["font"]) if art["font"] else None
    for v in variants:
        style, name = v["style"], v["frame"]
        if style not in STYLES or any(row["style"] == style for row in entries):
            raise ValueError("Expected a unique cover style")
        if not re.fullmatch(r"frame-[0-9]{2}\.png", name):
            raise ValueError("Use a numbered frame PNG beside source.json")
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024**2:
            raise ValueError("Expected a local cover frame")
        at = number(v["at"], 0, 1800, "source time")
        box = v.get("box")
        if box is not None:
            if not isinstance(box, list) or len(box) != 4:
                raise ValueError("Expected a normalized face box")
            x, y, w, h = [number(n, 0, 1, "box") for n in box]
            if not w or not h or x+w > 1.00001 or y+h > 1.00001:
                raise ValueError("Invalid face bounds")
        with Image.open(path, formats=["PNG"]) as frame:
            if frame.size != SIZE:
                raise ValueError("Use a 1080 x 1920 clean frame")
            photo = frame.convert("RGB")
        if not (stage/name).exists():
            photo.save(stage/name)
        result = render(photo, style, art["title"], art["series"], art["accent"], font,
                        dict(box=box) if box else None)
        output = f"cover-{style}.png"
        result.save(stage/output)
        images.append((style, result, at))
        entries.append(dict(style=style, frame=name, at=at, box=box))
        outputs.append(dict(style=style, file=output, at=at))
    preview(images, art["accent"]).save(stage/"mobile.jpg", quality=93, subsampling=0)
    report.update(variants=outputs, mobile="mobile.jpg", source="source.json")
    data = dict(coverVersion=1, variants=entries, **art)
    for name, payload in (("source.json", data), ("covers.json", report)):
        (stage/name).write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                          allow_nan=False)+"\n", encoding="utf-8")


def create(args):
    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("Choose a new output directory")
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        stage = folder / "release"
        stage.mkdir()
        if args.source:
            if args.input or args.at is not None or args.clip:
                raise ValueError("Use --source alone to re-render saved frames")
            source = local(args.source)
            data = read(source)
            if data.get("coverVersion") != 1:
                raise ValueError("Expected a v1 cover source")
            art = artwork(args, data)
            compose(stage, source.parent, data["variants"], art, dict(vision="saved", ranking=[]))
        else:
            if not args.input or not 1 <= args.samples <= 24:
                raise ValueError("Choose a video or project and 1 to 24 samples")
            video, defaults = raw_input(args.input, args.clip)
            art = artwork(args, defaults)
            variants, report = select(video, args, folder, stage)
            compose(stage, folder, variants, art, report)
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
        for file in stage.iterdir():
            with (out/file.name).open("xb") as target, file.open("rb") as src:
                shutil.copyfileobj(src, target)
    return out / "covers.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, help="Local raw video or project.json")
    parser.add_argument("--out", "-o", type=Path, required=True, help="Fresh output directory")
    parser.add_argument("--source", type=Path, help="Re-render saved source.json and clean frames")
    parser.add_argument("--clip", help="Project video clip ID (default first visible raw take)")
    parser.add_argument("--at", type=float, help="Pin all styles to this second in the raw video")
    parser.add_argument("--samples", type=int, default=12, help="1–24 candidate frames")
    parser.add_argument("--no-vision", action="store_true", help="Skip local macOS face analysis")
    parser.add_argument("--title", help="Headline, up to 72 characters")
    parser.add_argument("--series", help="Short episode label, up to 32 characters")
    parser.add_argument("--brand", help="Brand kit JSON or built-in palette for the accent")
    parser.add_argument("--accent", help="Override the accent with #RRGGBB")
    parser.add_argument("--font", help="Installed title font family")
    args = parser.parse_args()
    try:
        print(create(args))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError,
            ArithmeticError, subprocess.SubprocessError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
