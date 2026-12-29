"""Render a Reel Studio v2 project and verify stream timing before delivery."""
import argparse
import json
import tempfile
from pathlib import Path

from captions import FPS, timecode, write_srt
from compositor import render_video
from mix import mix
from tracks import bus
from project import FRAME_RATES, portable, validate
from reel import FF, dimensions, probe, run


def outputs(project, work, destination, duck):
    fps = project.get("fps", FPS)
    p = portable(project, destination)
    (work/"project.json").write_text(json.dumps(p, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    lines = ["# "+project["name"], "", f"{p['width']} × {p['height']} · {fps} fps",
             "", "| Track | Clip | Start | End | Rate | Gain |", "| --- | --- | --- | --- | --- | --- |"]
    cues = []
    for c in sorted(bus(p)["clips"], key=lambda item:(item["at"],item["track"])):
        start = round(c["at"]*fps)
        end = start+round(c["duration"]*fps)
        name = c["id"].replace("|", r"\|").replace("\n", " ")
        lines.append(f"| {c['track']} | {name} | {timecode(start, fps)} | {timecode(end, fps)} "
                     f"| {c['speed']}× | {c['volume']} |")
        if c.get("caption"):
            cues.append((start, end, c["text"]))
    if cues:
        write_srt(cues, work/"captions.srt", fps)
    if p.get("markers"):
        lines += ["", "## Markers", ""]
        for marker in sorted(p["markers"], key=lambda m: m["at"]):
            label = " ".join(marker["label"].splitlines())
            lines.append(f"- {timecode(round(marker['at'] * fps), fps)} · {label}")
    if duck:
        lines += ["", "Dialogue ducking enabled for separate audio tracks."]
    (work/"build.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


def render(project, root, output, size=None, fmt="mp4", progress=None, duck=False, fps=None):
    output = Path(output).expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a fresh output directory: {output}")
    if fmt not in ("mp4", "webm"):
        raise ValueError("Format must be mp4 or webm")
    data = validate(project, root, fps=fps)
    if size:
        w,h = dimensions(data, size)
        if max(w,h)>4096:
            raise ValueError("Choose dimensions up to 4096 pixels per side")
        ratio = min(w/data["width"], h/data["height"])
        for c in data["clips"]:
            if c["kind"] == "text":
                c["fontSize"] = min(1200,max(1,round(c["fontSize"]*ratio)))
        data.update(width=w, height=h)
    duration = max(c["at"]+c["duration"] for c in data["clips"])
    notify = progress or (lambda value: None)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        silent, sound = work/"layers.mp4", work/"audio.wav"
        final = work/("export."+fmt)
        notify(.01)
        playback = bus(data)
        audio = mix(playback, sound, duck)
        notify(.08)
        render_video(playback, silent, lambda v: notify(.08+.78*v))
        cmd = FF + ["-i", str(silent)]
        if audio:
            cmd += ["-i", str(sound), "-map", "0:v:0", "-map", "1:a:0", "-c:a",
                    "aac" if fmt == "mp4" else "libopus", "-b:a", "192k"]
        if fmt == "mp4":
            cmd += ["-c:v","copy","-movflags","+faststart"]
        else:
            cmd += ["-c:v","libvpx-vp9","-b:v","0","-crf","25","-row-mt","1","-cpu-used","4"]
        run(cmd + ["-map_metadata", "-1", str(final)])
        notify(.95)
        check = probe(final)
        if (check["width"] != data["width"] or check["height"] != data["height"]
                or abs(check["duration"]-duration) > .05 or bool(check["audio"]) != audio
                or (check["audio_duration"] and abs(check["audio_duration"]-duration) > .06)):
            raise ValueError(f"Unexpected output streams: {check}")
        run(FF + ["-xerror","-i",str(final),"-f","null","-"])
        outputs(data, work, output.resolve(), duck)
        output.mkdir()
        for file in (final, work/"captions.srt", work/"build.md", work/"project.json"):
            if file.is_file():
                file.rename(output/file.name)
    notify(1)
    return output/final.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    for mode in ("render", "check"):
        sub = modes.add_parser(mode)
        sub.add_argument("project", type=Path)
        sub.add_argument("--fps", type=int, choices=FRAME_RATES, help="Override the project frame rate")
        if mode == "render":
            sub.add_argument("--out", "-o", required=True, type=Path)
            sub.add_argument("--size", help="Output resolution, e.g. 1080x1920")
            sub.add_argument("--format", choices=("mp4","webm"), default="mp4")
            sub.add_argument("--duck", action="store_true", help="Attenuate separate audio under video dialogue")
    args = parser.parse_args()
    try:
        path = args.project.expanduser().resolve(strict=True)
        project = json.loads(path.read_text(encoding="utf-8"))
        if args.action == "check":
            data = validate(project, path.parent, fps=args.fps)
            clips = data["clips"]
            print(json.dumps({"clips":len(clips), "fps": data["fps"], "seconds":max(c["at"]+c["duration"] for c in clips)}))
        else:
            print(render(project, path.parent, args.out, args.size, args.format, duck=args.duck, fps=args.fps))
    except (OSError, ValueError, ImportError, KeyError, TypeError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
