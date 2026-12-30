"""Create editable HyperFrames scenes and optionally insert them into an edited timeline."""
import argparse
from html import escape
import json
import os
from pathlib import Path
import shutil
from string import Template
import subprocess
import tempfile

import hf_chart
import hf_comparison
import hf_diagram
import hf_infographic
import hf_walkthrough
from hf_design import heading, label
from animate import FONTS, fit
from project import FRAME_RATES, color, frames, number, string, validate
from reel import run
from visual_repair import _relink


ASSETS = Path(__file__).resolve().parents[1] / "assets/hyperframes"
VERSION = "0.10.82"
RUNTIME = Path.home() / ".local/share/reel-studio" / ("hyperframes-" + VERSION)
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def node_bin():
    # GUI launches may see an older system Node than an interactive nvm shell.
    candidates = [Path(p) for p in (shutil.which("node"), "/opt/homebrew/bin/node") if p]
    candidates += sorted((Path.home()/".nvm/versions/node").glob("v*/bin/node"), reverse=True)
    for node in candidates:
        try:
            version = subprocess.check_output([str(node), "--version"], text=True, timeout=5)
            if tuple(map(int, version.strip().lstrip("v").split("."))) >= (22, 19, 0):
                return node.parent
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
    raise ValueError("Install Node.js 22.19 or newer with npm")


def environment():
    safe = {k: os.environ[k] for k in ("HOME", "USER", "TMPDIR", "LANG", "LC_ALL", "SHELL",
                                       "XDG_CACHE_HOME", "HYPERFRAMES_BROWSER_PATH") if k in os.environ}
    return dict(safe, PATH=str(node_bin()) + os.pathsep + os.environ.get("PATH", ""),
                CI="1", DO_NOT_TRACK="1", HYPERFRAMES_NO_TELEMETRY="1",
                HYPERFRAMES_NO_UPDATE_CHECK="1", HYPERFRAMES_NO_AUTO_INSTALL="1",
                HYPERFRAMES_NO_OPTIONAL_INSTALL="1", HYPERFRAMES_SKIP_SKILLS="1")


def setup():
    """Only this explicit command installs packages, in a dedicated per-user directory."""
    env = environment()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    for name in ("package.json", "package-lock.json"):
        dest = RUNTIME/name
        if dest.is_symlink() or (dest.exists() and dest.read_bytes() != (ASSETS/name).read_bytes()):
            raise ValueError(f"Unexpected package manifest at {dest}")
        if not dest.exists():
            shutil.copyfile(ASSETS/name, dest)
    subprocess.run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--prefer-offline"],
                   cwd=RUNTIME, env=env, check=True, timeout=360)
    print(f"Installed HyperFrames {VERSION} in {RUNTIME}")


def text(value, limit, field):
    value = " ".join(string(value, limit, field).split())
    if not value.isprintable():
        raise ValueError(f"Unsupported control character in {field}")
    return value


def composition(value, label, *, duration=3, progress=None, brand="", accent="#77EBC6",
                background="#0B1119", width=1080, fps=30):
    """Build a script-free HTML animation. Text values only enter escaped text nodes."""
    if type(width) is not int or width not in (720, 1080) or type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError("Use width 720 or 1080 and a supported project frame rate")
    value = text(value, 18, "value")
    label = text(label, 48, "label")
    brand = text(brand, 20, "brand") if brand != "" else ""
    accent, background = color(accent), color(background)
    if accent.lower() == background.lower():
        raise ValueError("Choose different accent and background colors")
    metric = progress is not None
    fraction = number(progress, 0, 1, "progress") if metric else 0
    seconds = frames(number(duration, 1, 10, "duration"), fps)
    font_path = next((p for p in FONTS if Path(p).is_file()), None)
    if not font_path:
        raise ValueError("Install Arial Bold or DejaVu Sans Bold to measure text")
    font, _ = fit(value, font_path, 542 if metric else 816, 242, 211)
    brightness = sum(int(background[k:k+2], 16)*w for k, w in zip((1, 3, 5), (.21, .72, .07)))
    ribbons = []
    for i in range(24):
        d = f"M -270 {250+i*17} C 320 {500-i*18}, 680 {-200+i*34}, 1350 {240-i*6}"
        ribbons.append(f'          <path d="{d}" opacity="{.17+i*.022:.3f}"/>')
    spec = dict(value=value, label=label, brand=brand, accent=accent, background=background,
                duration=seconds, fps=fps, width=width, progress=progress)
    markup = Template((ASSETS/"index.html").read_text(encoding="utf-8")).substitute(
        value=escape(value), label=escape(label), brand=escape(brand),
        kind="metric" if metric else "title", width=width, height=width*16//9,
        widthpx=f"{width}px", heightpx=f"{width*16//9}px", scale=width/1080, fps=fps,
        duration=f"{seconds:.8f}", seconds=f"{seconds:.8f}s", fontpx=f"{font.size}px",
        captionpx=f"{round(860+font.size*1.12)}px", accent=accent,
        accent17=accent+"17", accent33=accent+"33", background=background,
        ink="#FBFCFA" if brightness < 140 else "#0B1119", ribbons="\n".join(ribbons),
        angle=f"{fraction*360:.5f}deg", offset=f"{1000*(1-fraction):.5f}", marker=int(fraction > 0))
    return spec, markup


_SCENES = {"chart": (5, hf_chart.draw), "diagram": (5, hf_diagram.draw),
           "comparison": (2, hf_comparison.draw), "walkthrough": (4, hf_walkthrough.draw),
           "infographic": (3, hf_infographic.draw)}


def _fields(obj, allowed, name):
    if not isinstance(obj, dict) or set(obj) - allowed:
        raise ValueError(f"{name} must be an object with only: {', '.join(sorted(allowed))}")


def _optional(obj, key, limit):
    value = obj.get(key, "")
    return "" if value == "" else text(value, limit, key)


def _items(raw, kind, maximum, seconds, fps):
    if not isinstance(raw, list) or not 2 <= len(raw) <= maximum:
        raise ValueError(f"{kind} expects 2..{maximum} items")
    allowed = {"label", "detail", "cue"}
    if kind == "chart":
        allowed.update(("unit", "value"))
    elif kind in ("comparison", "infographic"):
        allowed.add("value")
    result = []
    for i, row in enumerate(raw):
        _fields(row, allowed, f"items[{i}]")
        if ("cue" in row) != ("cue" in raw[0]):
            raise ValueError("Set all item cues or omit them all for automatic timing")
        default = min(seconds * .6, seconds - .5) * i / (len(raw)-1)
        cue = frames(number(row.get("cue", default), 0, seconds-.5+1e-8, "cue"), fps)
        if cue > seconds-.5+1e-8:
            cue = frames(cue - 1/fps, fps)
        if result and result[-1]["cue"] >= cue:
            raise ValueError("Use increasing cue times on distinct frames")
        item = dict(label=text(row.get("label"), 26, "label"),
                    detail=_optional(row, "detail", 40), cue=cue)
        if kind == "chart":
            item.update(value=number(row.get("value"), 0, 1000000, "value"),
                        unit=_optional(row, "unit", 5))
        elif "value" in allowed:
            item["value"] = text(row.get("value"), 14, "value")
        result.append(item)
    if kind == "chart" and (len({i["unit"] for i in result}) != 1
                            or not any(i["value"] for i in result)):
        raise ValueError("Use one shared chart unit and at least one positive value")
    return result


def scene_composition(scene, fps=None, layout="full"):
    """Build a reproducible script-free explainer from a strict local JSON object."""
    _fields(scene, {"type", "items", "brand", "title", "accent", "background", "width",
                    "fps", "duration", "layout"}, "scene")
    kind = scene.get("type")
    if not isinstance(kind, str) or kind not in _SCENES:
        raise ValueError("Choose type " + ", ".join(_SCENES))
    maximum, draw = _SCENES[kind]
    width, rate = scene.get("width", 1080), scene.get("fps", 30)
    for speed in (rate, fps if fps is not None else rate):
        if type(speed) is not int or speed not in FRAME_RATES:
            raise ValueError(f"Choose fps from {FRAME_RATES}")
    fps = fps or rate
    if type(width) is not int or width not in (720, 1080):
        raise ValueError("Use width 720 or 1080")
    layout = scene.get("layout", layout)
    if layout not in ("full", "compact", "lower"):
        raise ValueError("Choose layout full, compact or lower")
    seconds = frames(number(scene.get("duration", 4), 1, 10, "duration"), fps)
    items = _items(scene.get("items"), kind, maximum, seconds, fps)
    title, brand = text(scene.get("title"), 48, "title"), _optional(scene, "brand", 20)
    accent = color(scene.get("accent", "#77EBC6"))
    base = color(scene.get("background", "#0B1119"))
    if accent.lower() == base.lower():
        raise ValueError("Choose different accent and background colors")
    brightness = sum(int(base[k:k+2], 16)*w for k, w in zip((1, 3, 5), (.21, .72, .07)))
    ink = "#FBFCFA" if brightness < 140 else "#0B1119"
    spec = dict(type=kind, title=title, brand=brand, accent=accent, background=base,
                duration=seconds, fps=fps, width=width, items=items)
    # Keep a preview portable. Reapply caption placement when it is first attached.
    if "layout" in scene or layout != "full":
        spec["layout"] = layout
    traces = [f'<path opacity=".24" d="M0 {40+i*18} Q420 {500-i*17} 820 {180+i*10} T1350 {170+i*14}"/>'
              for i in range(16)]
    markup = Template((ASSETS/"scene.html").read_text(encoding="utf-8")).substitute(
        lang="ru" if any("А" <= c <= "я" for c in title) else "en",
        title=escape(title), width=width, height=width*16//9, scale=width/1080, fps=fps,
        duration=f"{seconds:.8f}", accent=accent, base=base, ink=ink, layout=layout,
        brand=label(brand, 184, 150, 500, 64, 34, color=accent),
        heading=heading(title), traces="\n".join(traces),
        body=draw(items, accent, ink))
    return spec, markup


def verify(movie, spec):
    fields = "stream=codec_name,codec_type,width,height,duration,nb_frames"
    data = json.loads(run(["ffprobe", "-v", "error", "-show_entries", fields,
                           "-of", "json", str(movie)]).stdout)
    streams = data["streams"]
    if len(streams) != 1 or streams[0].get("codec_type") != "video":
        raise ValueError("Expected one silent video track")
    video = streams[0]
    if (video["codec_name"] != "h264" or video["width"] != spec["width"]
            or video["height"] != spec["width"]*16//9
            or int(video["nb_frames"]) != round(spec["fps"]*spec["duration"])
            or abs(float(video["duration"])-spec["duration"]) > .5/spec["fps"]):
        raise ValueError("Unexpected HyperFrames codec, dimensions or timing")


def render(folder, spec):
    cli = RUNTIME/"node_modules/.bin/hyperframes"
    manifest = RUNTIME/"node_modules/hyperframes/package.json"
    if not cli.is_file() or not manifest.is_file() or json.loads(manifest.read_text())["version"] != VERSION:
        raise ValueError("Run hyperframes.py setup first, or request --html-only")
    env = environment()
    chrome = Path(env.get("HYPERFRAMES_BROWSER_PATH") or CHROME).expanduser().resolve()
    if not chrome.is_file() or not os.access(chrome, os.X_OK):
        raise ValueError("Set HYPERFRAMES_BROWSER_PATH to a local Chrome executable")
    env["HYPERFRAMES_BROWSER_PATH"] = str(chrome)
    lint = subprocess.run([str(cli), "lint", ".", "--json"], cwd=folder, env=env,
                          capture_output=True, text=True, timeout=60)
    if lint.returncode or not json.loads(lint.stdout).get("ok"):
        raise ValueError("HyperFrames lint failed. " + (lint.stdout or lint.stderr)[-900:])
    movie = folder/"insert.mp4"
    subprocess.run([str(cli), "render", ".", "--fps", str(spec["fps"]), "--workers", "1",
                    "--no-browser-gpu", "--quiet", "--output", str(movie)],
                   cwd=folder, env=env, check=True, timeout=300)
    verify(movie, spec)


def _active(clips, at, duration):
    return [c for c in clips if c["kind"] != "audio" and
            at < c["at"] + c["duration"] - 1e-8 and c["at"] < at + duration - 1e-8]


def attach(source, data, project, out, at, duration):
    fps, clips = project["fps"], project["clips"]
    at = frames(number(at, 0, 86400, "at"), fps)
    if at + duration > max(c["at"]+c["duration"] for c in clips) + 1e-8:
        raise ValueError("Choose an insert that fits inside the existing edit")
    # Do not edit track settings, replace footage, or cover timed dialogue captions.
    # Producer reserves track 3 for inserts, with only a descriptive name.
    # Check the raw row too. Mixer validation drops editor-only locks and guards.
    raw = data.get("trackSettings", {})
    states = project.get("trackSettings", {})
    protected = {int(i) for i in (*raw, *states)}
    if raw.get("3") == states.get("3") == {"name": "Graphics"}:
        protected.discard(3)
    protected.update(int(i) for i in data.get("lockedTracks", []))
    # A previous silent insert can share its lane outside its own time window.
    occupied = protected | {c["track"] for c in clips if not (
        c["kind"] == "video" and c["id"].startswith("hf-") and c.get("volume") == 0
        and (c["at"] >= at + duration - 1e-8 or c["at"] + c["duration"] <= at + 1e-8))}
    active = _active(clips, at, duration)
    lower = max((c["track"] for c in active if not c.get("caption")), default=-1)
    upper = min((c["track"] for c in active if c.get("caption")), default=32)
    track = next((i for i in range(lower+1, upper) if i not in occupied), None)
    if track is None:
        raise ValueError("Free a track above the picture and below any active dialogue captions")
    ids = {c["id"] for c in clips}
    name = next(f"hf-{i}" for i in range(len(ids)+1) if f"hf-{i}" not in ids)
    _relink(data, source.parent, out)
    data["clips"].append(dict(id=name, kind="video", path="insert.mp4", track=track,
                              at=at, duration=duration, volume=0, fit="contain"))
    return data


def _edit(project):
    source = Path(project).expanduser().resolve(strict=True)
    if not source.is_file():
        raise ValueError("Provide a local project JSON file")
    data = json.loads(source.read_text(encoding="utf-8"))
    validated = validate(data, source.parent)
    # normalize_clip retains text captions but omits the karaoke flag on image plates.
    for raw, clip in zip(data["clips"], validated["clips"]):
        if clip["kind"] == "image" and raw.get("karaoke") is True:
            clip["caption"] = True
    return source, data, validated


def create(out, *, project=None, at=None, html_only=False, scene=None, **options):
    out = Path(out).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a fresh output directory")
    if project is None and at is not None:
        raise ValueError("--at requires --project")
    if project is not None:
        if at is None or html_only:
            raise ValueError("Use --project with --at and a rendered insert")
        source, data, validated = _edit(project)
        options["fps"] = validated["fps"]
    if scene is None:
        spec, markup = composition(**options)
    else:
        layout = "full"
        if project is not None and isinstance(scene, dict):
            fps = validated["fps"]
            start = frames(number(at, 0, 86400, "at"), fps)
            length = frames(number(scene.get("duration", 4), 1, 10, "duration"), fps)
            captions = [c for c in _active(validated["clips"], start, length) if c.get("caption")]
            if captions:
                layout = "lower" if all(c["y"] < .35 for c in captions) else "compact"
        spec, markup = scene_composition(scene, layout=layout, **options)
    updated = None
    if project is not None:
        updated = attach(source, data, validated, out.resolve(), at, spec["duration"])
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)
        (stage/"index.html").write_text(markup, encoding="utf-8")
        files = ["index.html", "card.json"]
        if not html_only:
            render(stage, spec)
            files.append("insert.mp4")
        for filename, obj in (("card.json", spec), ("project.json", updated)):
            if obj:
                (stage/filename).write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2)+"\n",
                                            encoding="utf-8")
        if updated:
            files.append("project.json")
        out.mkdir(mode=0o700)
        for name in files:
            (stage/name).rename(out/name)
    return out


def compose(spec, out, *, words=None, at=None, project=None, html_only=False, offline=False, line=None):
    """Render only validated data. Never load an existing page or its scripts."""
    import hf_compose
    import hf_html
    import hf_paint

    out = out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a fresh output directory")
    fps = updated = engine = None
    if project is not None:
        if at is None or html_only:
            raise ValueError("Use --project with --at and a rendered insert")
        source, data, validated = _edit(project)
        fps = validated["fps"]
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)
        animation, start, notes = hf_compose.prepare(spec, stage, words, 0 if at is None else at, fps)
        if line and (line["fps"], line["at"], line["duration"]) != (animation["fps"], start, animation["duration"]):
            raise ValueError("Edited timing changed while preparing this line. Re-select it.")
        if project is not None:
            updated = attach(source, data, validated, out.resolve(), start, animation["duration"])
        markup = hf_html.markup(animation)
        if line:
            markup = markup.replace('<div class="layer text ', '<div dir="auto" class="layer text ')
        (stage/"index.html").write_text(markup, encoding="utf-8")
        names = ["index.html", "animation.md", "animation.json"]
        if not html_only:
            if offline:
                hf_paint.render(stage, animation)
                verify(stage/"insert.mp4", animation)
                engine = "Pillow and FFmpeg"
            else:
                render(stage, animation)
                engine = "HyperFrames " + VERSION
            names.append("insert.mp4")
        if updated:
            names.append("project.json")
        if line:
            names.append("line.json")
        for name, obj in (("animation.json", animation), ("project.json", updated), ("line.json", line)):
            if obj:
                (stage/name).write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2)+"\n",
                                        encoding="utf-8")
        report = hf_compose.report(animation, start, notes, engine, updated)
        (stage/"animation.md").write_text(report, encoding="utf-8")
        # Publish an allowlist only. Native renderers can leave working files behind.
        assets = [layer["file"] for layer in animation["layers"] if layer["kind"] == "image"]
        out.mkdir(mode=0o700)
        published = []
        try:
            if assets:
                (out/"assets").mkdir(mode=0o700)
            for name in assets + names:
                (stage/name).chmod(0o600)
                os.link(stage/name, out/name)
                published.append(out/name)
        except OSError:
            for path in published:
                path.unlink(missing_ok=True)
            if assets and (out/"assets").is_dir():
                (out/"assets").rmdir()
            out.rmdir()
            raise
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("setup", help="Install the optional locked npm runtime")
    card = commands.add_parser("create", help="Build one silent 9:16 insert")
    card.add_argument("--out", type=Path, required=True)
    card.add_argument("--value", required=True)
    card.add_argument("--label", required=True)
    card.add_argument("--brand", default="")
    card.add_argument("--duration", type=float, default=3)
    card.add_argument("--progress", type=float)
    card.add_argument("--accent", default="#77EBC6")
    card.add_argument("--background", default="#0B1119")
    card.add_argument("--width", type=int, choices=(720, 1080), default=1080)
    card.add_argument("--project", type=Path)
    card.add_argument("--at", type=float, help="Seconds on the edited timeline")
    card.add_argument("--html-only", action="store_true")
    scene = commands.add_parser("scene", help="Build one chart, diagram, comparison, infographic or walkthrough")
    scene.add_argument("--spec", type=Path, required=True, help="Local scene JSON or generated card.json")
    scene.add_argument("--out", type=Path, required=True)
    scene.add_argument("--project", type=Path)
    scene.add_argument("--at", type=float, help="Seconds on the edited timeline")
    scene.add_argument("--html-only", action="store_true")
    layers = commands.add_parser("compose", help="Build a layered insert timed to edited narration")
    layers.add_argument("--spec", type=Path, required=True, help="Local layer JSON or generated animation.json")
    layers.add_argument("--out", type=Path, required=True)
    layers.add_argument("--words", type=Path, help="Edited word timestamps for anchor layers")
    layers.add_argument("--project", type=Path, help="Attach to a copy of this project")
    layers.add_argument("--at", type=float, help="Edited start in seconds, required with --project")
    mode = layers.add_mutually_exclusive_group()
    mode.add_argument("--html-only", action="store_true", help="Only build editable preview files")
    mode.add_argument("--offline", action="store_true", help="Render with Pillow and FFmpeg without a browser")
    args = vars(parser.parse_args())
    try:
        action = args.pop("action")
        if action == "setup":
            setup()
        elif action == "compose":
            print(compose(**args))
        else:
            if "spec" in args:
                path = args.pop("spec").expanduser()
                if not path.is_file() or path.stat().st_size > 65536:
                    raise ValueError("Provide a local scene JSON file up to 64 KiB")
                args["scene"] = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(args["scene"], dict):
                    raise ValueError("Expected a JSON scene object")
            print(create(**args))
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
