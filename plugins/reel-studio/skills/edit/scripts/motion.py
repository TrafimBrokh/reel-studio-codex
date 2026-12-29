"""Render timed lower thirds, numbered lists and callouts with optional Remotion."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from captions import FPS, read_srt
from project import color, media_info, number, string, validate

TEMPLATE = Path(__file__).resolve().parents[1] / "assets/motion"
RUNTIME = Path.home() / ".local/share/reel-studio/motion-4.0.550"
CLI = RUNTIME / "node_modules/.bin/remotion"


def install():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    manifest = RUNTIME / "package.json"
    if manifest.exists() and manifest.read_bytes() != (TEMPLATE / manifest.name).read_bytes():
        raise ValueError(f"Unexpected runtime package at {manifest}. Check it before installing.")
    shutil.copyfile(TEMPLATE / manifest.name, manifest)
    shutil.copyfile(TEMPLATE / "package-lock.json", RUNTIME / "package-lock.json")
    subprocess.run(["npm", "install", "--ignore-scripts", "--no-fund", "--no-audit",
                    "--prefer-offline"], check=True, cwd=RUNTIME)
    subprocess.run([str(CLI), "browser", "ensure"], check=True, cwd=RUNTIME)


def label(value):
    return " ".join(string(value, 100, "label").split())


def prepare(project, script, srt=None):
    """Compile data to render props. Accept a cue ordinal or absolute edit times."""
    fps = project.get("fps", 30)
    cues = list(read_srt(srt)) if srt else []
    if not isinstance(script, dict) or not isinstance(script.get("items"), list):
        raise ValueError("Expected a script with an items list")
    items = []
    for row in script["items"]:
        if not isinstance(row, dict) or row.get("kind") not in ("lower-third", "list", "callout"):
            raise ValueError("Choose lower-third, list or callout")
        kind = row["kind"]
        fallback = None
        if "cue" in row:
            cue = row["cue"]
            if type(cue) is not int or not 1 <= cue <= len(cues) or "at" in row:
                raise ValueError("Choose either at or a valid 1-based cue with --srt")
            a, b, fallback = cues[cue - 1]
            start, end = round(a * fps / FPS), round(b * fps / FPS)
        else:
            start = round(number(row["at"], 0, 86400, "at") * fps)
            end = start + 3 * fps
        if "duration" in row:
            end = start + round(number(row["duration"], 0, 180, "duration") * fps)
        frames = end - start
        if frames < 3:
            raise ValueError("Each graphic needs at least three frames")
        x, y = {"lower-third": (.08, .68), "callout": (.36, .44), "list": (.08, .28)}[kind]
        card = {"kind": kind, "from": start, "frames": frames,
                "x": number(row.get("x", x), .04, .96, "x"),
                "y": number(row.get("y", y), .04, .96, "y")}
        if "accent" in row:
            card["accent"] = color(row["accent"])
        if kind == "list":
            if not isinstance(row["rows"], list) or not 1 <= len(row["rows"]) <= 7:
                raise ValueError("Use 1–7 strings or timed entries in rows")
            card["rows"] = []
            for n, value in enumerate(row["rows"]):
                default = n * min(.32, frames / (fps * len(row["rows"])))
                entry = value if isinstance(value, dict) else {"text": value}
                delay = round(number(entry.get("delay", default), 0, 180, "delay") * fps)
                if delay >= frames - 1:
                    raise ValueError("List row starts too late. Extend the graphic.")
                card["rows"].append({"text": label(entry["text"]), "delay": delay})
        else:
            card["text"] = label(row.get("text", fallback))
            if kind == "lower-third" and row.get("detail"):
                card["detail"] = label(row["detail"])
        items.append(card)
    if not items:
        raise ValueError("Add at least one graphic")
    first = min(item["from"] for item in items)
    for item in items:
        item["from"] -= first
    total = max(item["from"] + item["frames"] for item in items)
    if total > fps * 180:
        raise ValueError("Split graphics spanning over 3 minutes into shorter sections")
    return first / fps, dict(items=items, frames=total, fps=fps, width=project.get("width", 1080),
                             height=project.get("height", 1920), accent=color(script.get("accent", "#8EF4BF")))


def write_json(data, path):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def render(props, target, preview, *, jsx=None, composition="Motion"):
    if not CLI.is_file():
        raise ValueError("First run motion.py setup to install Remotion and the rendering browser")
    with tempfile.TemporaryDirectory(dir=RUNTIME) as temp:
        entry = Path(temp) / "overlay.jsx"
        entry.write_bytes(jsx if jsx is not None else (TEMPLATE / entry.name).read_bytes())
        command = [str(CLI), "render", str(entry), composition, str(target),
                   "--props=" + str(target.parent / "props.json"), "--image-format=png",
                   "--codec=prores", "--pixel-format=yuva444p10le", "--prores-profile=4444",
                   "--muted", "--concurrency=2"]
        if preview:
            command.append("--is-production=false")
        subprocess.run(command, cwd=RUNTIME, check=True)
    info = media_info(target)
    if (not info["alpha"] or (info["width"], info["height"]) != (props["width"], props["height"])
            or abs(info["duration"] * props["fps"] - props["frames"]) > .5):
        raise ValueError("Unexpected output dimensions, duration or alpha channel")


def build(source, script, out, srt=None, preview=False):
    source = source.expanduser().resolve(strict=True)
    project = json.loads(source.read_text(encoding="utf-8"))
    validate(project, source.parent, allow_empty=True)
    at, props = prepare(project, json.loads(script.read_text(encoding="utf-8")), srt)
    attach(source, project, out, at, props, preview, script=script, srt=srt)


def attach(source, project, out, at, props, preview, *, script=None, srt=None,
           jsx=None, composition="Motion"):
    """Stage an editable motion layer. Pass only bundled or explicitly approved JSX."""
    out = out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a fresh output directory: {out}")
    clips = project["clips"]
    layer = 1 + max((clip["track"] for clip in clips), default=-1)
    if layer > 31:
        raise ValueError("Free the top track before adding graphics")
    for clip in clips:
        if clip.get("path"):
            clip["path"] = os.path.relpath((source.parent / clip["path"]).resolve(), out.resolve())
    names = {clip["id"] for clip in clips}
    name = next(f"motion-{i}" for i in range(len(names) + 1) if f"motion-{i}" not in names)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        work = Path(temp) / "motion"
        work.mkdir()
        write_json(props, work / "props.json")
        if script:
            shutil.copyfile(script, work / "graphics.json")
        if srt:
            shutil.copyfile(srt, work / "timing.srt")
        if jsx is None:
            shutil.copyfile(TEMPLATE / "overlay.jsx", work / "overlay.jsx")
        else:
            (work / "overlay.jsx").write_bytes(jsx)
        for file in ("package.json", "package-lock.json"):
            shutil.copyfile(TEMPLATE / file, work / file)
        if jsx is None and composition == "Motion":
            render(props, work / "layer.mov", preview)
        else:
            render(props, work / "layer.mov", preview, jsx=jsx, composition=composition)
        clips.append(dict(kind="video", id=name, path="layer.mov", at=at, track=layer,
                          duration=props["frames"] / props["fps"], volume=0, fit="contain"))
        write_json(project, work / "project.json")
        out.mkdir()
        for file in work.iterdir():
            file.rename(out / file.name)
    print(out / "project.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("setup", help="Install optional dependencies in the user runtime")
    edit = sub.add_parser("add", help="Render and attach a transparent ProRes 4444 layer")
    edit.add_argument("project", type=Path)
    edit.add_argument("script", type=Path)
    edit.add_argument("--srt", type=Path, help="Edit-timed subtitles for cue ordinals")
    edit.add_argument("--out", "-o", type=Path, required=True)
    edit.add_argument("--test-render", action="store_true", help="Non-production tests only")
    args = parser.parse_args()
    try:
        if args.action == "setup":
            install()
        else:
            build(args.project, args.script, args.out, args.srt, args.test_render)
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
