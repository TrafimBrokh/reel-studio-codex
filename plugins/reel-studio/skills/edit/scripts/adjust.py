"""Build reversible color adjustment layers over the lower tracks of a project."""
import argparse
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

from compositor import render_video
from grade import grade_filter, normalize
from project import integer, number, portable, validate
from reel import FF, local
from tracks import bus


def plans(layers, project):
    """Snap intervals to the timeline's frame grid. Same-track grades stack in list order."""
    if not isinstance(layers, list):
        raise ValueError("Supply a JSON list of adjustment layers")
    fps = project["fps"]
    stop = max(round((c["at"]+c["duration"])*fps) for c in project["clips"])
    result = []
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("Each layer must be a JSON object")
        unknown = layer.keys() - {"above", "at", "duration", "opacity", "grade", "fadeIn", "fadeOut"}
        if unknown:
            raise ValueError(f"Unknown layer parameters: {sorted(unknown)}")
        at = math.floor(number(layer.get("at", 0), 0, stop/fps, "at")*fps + .5 + 1e-9)
        length = number(layer.get("duration", (stop-at)/fps), 0, 86400, "duration")
        count = math.floor(length*fps + .5 + 1e-9)
        if count <= 0 or at+count > stop:
            raise ValueError("Adjustment must last at least one frame and fit inside the project")
        item = dict(above=integer(layer["above"], 0, 31, "above"), at=at/fps, duration=count/fps,
                    opacity=number(layer.get("opacity", 1), 0, 1, "opacity"),
                    grade=layer["grade"])
        for key in ["fadeIn", "fadeOut"]:
            item[key] = number(layer.get(key, 0), 0, count/fps, key)
        normalize(item["grade"])
        result.append(item)
    return sorted(result, key=lambda a: a["above"])


def cache_layer(project, layer, settings_dir, target):
    """Render the composite under the adjustment. Keep its audio on the original timeline."""
    fps, at, duration = project["fps"], layer["at"], layer["duration"]
    first = round(at*fps)
    stop = first + round(duration*fps)
    lower = [c for c in project["clips"] if c["track"] <= layer["above"]
             and c["kind"] != "audio" and c["at"] < at+duration and c["at"]+c["duration"] > at]
    if not lower:
        raise ValueError("No visible clips below this adjustment in the requested interval")
    # Keep original timing for transitions and animation. A silent span pads trailing gaps.
    lower.append(dict(kind="audio", track=0, at=0, duration=stop/fps))
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        scratch = Path(temp)
        chain = grade_filter(layer["grade"], scratch, settings_dir)
        render_video(bus(dict(project, clips=lower)), scratch/"stack.mp4")
        filters = (f"trim=start_frame={first}:end_frame={stop},setpts=PTS-STARTPTS,"
                   f"{chain},scale=out_color_matrix=bt709,format=yuv420p")
        result = subprocess.run(FF + ["-xerror", "-filter_threads", "2", "-i", "stack.mp4",
                                     "-an", "-vf", filters, "-c:v", "libx264", "-preset", "veryfast",
                                     "-crf", "15", "-colorspace", "bt709", str(target)],
                                cwd=scratch, capture_output=True, text=True, errors="replace")
        if result.returncode:
            raise ValueError(result.stderr[-1200:])


def build(source, recipe, out):
    source, recipe = local(source), local(recipe)
    out = Path(out).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a fresh output directory: {out}")
    raw = json.loads(source.read_text(encoding="utf-8"))
    # Rebuild from source layers instead of grading a previously generated cache twice.
    clips = [dict(c) for c in raw["clips"] if c.get("adjustmentCache") is not True]
    base = dict(raw, clips=clips)
    normalized = validate(base, source.parent)
    for c in clips:
        if c.get("path"):
            c["path"] = str((source.parent/c["path"]).resolve())
    layers = plans(json.loads(recipe.read_text(encoding="utf-8")), normalized)
    ids = {c["id"] for c in clips}
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        folder = Path(temp)/"edit"
        folder.mkdir()
        for i, layer in enumerate(layers, 1):
            ident = f"grade-{i:03}"
            while ident in ids:
                ident += "-"
            ids.add(ident)
            target = folder/f"{ident}.mp4"
            cache_layer(normalized, layer, recipe.parent, target)
            clips.append(dict(id=ident, track=layer["above"], kind="video", volume=0,
                              path=str(target), adjustmentCache=True,
                              **{k:layer[k] for k in ("at", "duration", "opacity", "fadeIn", "fadeOut")}))
            normalized = validate(base, source.parent)
            g = layer["grade"]
            if "lut" in g:
                g["lut"] = os.path.relpath((recipe.parent/g["lut"]).resolve(), out.resolve())
        exported = portable(base, out)
        for clip in exported["clips"]:
            if clip.get("adjustmentCache") is True:
                clip["path"] = Path(clip["path"]).name
        for name, data in [("layers", layers), ("project", exported)]:
            (folder/f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n",
                                               encoding="utf-8")
        out.mkdir()
        folder.replace(out)
    return out/"project.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--layers", type=Path, required=True, help="Layer recipe in JSON")
    parser.add_argument("--out", "-o", type=Path, required=True, help="New project directory")
    args = parser.parse_args()
    try:
        print(build(args.project, args.layers, args.out))
    except (KeyError, OSError, TypeError, ValueError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
