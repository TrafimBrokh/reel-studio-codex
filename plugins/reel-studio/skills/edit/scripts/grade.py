"""Preview or apply an SDR color grade, without modifying a source clip."""
import argparse
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

from project import media_info, number
from reel import FF, local

PRESETS = {
    "neutral": {},
    "portrait": dict(temperature=.18, shadows=.22, highlights=-.16, saturation=.96),
    "dusk": dict(temperature=-.34, tint=.09, contrast=1.09, saturation=.83),
    "amber": dict(temperature=.38, tint=.08, shadows=.13, saturation=1.09),
    "matte": dict(curve="0/0.07 0.27/0.27 0.66/0.71 1/0.94", saturation=.85),
    "silver": dict(saturation=0, contrast=1.18, shadows=.08),
}
LIMITS = {
    "exposure": (0, -4, 4), "contrast": (1, 0, 2), "saturation": (1, 0, 2),
    "shadows": (0, -1, 1), "highlights": (0, -1, 1),
    "temperature": (0, -1, 1), "tint": (0, -1, 1),
    "lut_mix": (1, 0, 1),
    "grain": (0, 0, 1), "vignette": (0, 0, 1), "distortion": (0, -.5, .5),
}
CURVES = {"curve": "master", "red": "r", "green": "g", "blue": "b"}


def points(value):
    """Only numeric knots reach the filter graph."""
    if not isinstance(value, str) or not 2 <= len(value.split()) <= 64:
        raise ValueError("A curve requires 2 to 64 space-separated x/y pairs")
    knots = []
    for pair in value.split():
        x, y = map(float, pair.split("/"))
        number(x, 0, 1, "curve x")
        number(y, 0, 1, "curve y")
        if knots and x-knots[-1][0] < .001:
            raise ValueError("Curve x coordinates must increase by at least 0.001")
        knots.append((x, y))
    return " ".join(f"{x:.7f}/{y:.7f}" for x, y in knots)


def normalize(settings):
    if not isinstance(settings, dict):
        raise ValueError("Expected a JSON object with grade controls")
    unknown = settings.keys() - LIMITS.keys() - CURVES.keys() - {"preset", "lut"}
    if unknown:
        raise ValueError(f"Unknown grade controls: {sorted(unknown)}")
    name = settings.get("preset", "neutral")
    if not isinstance(name, str) or name not in PRESETS:
        raise ValueError(f"Unknown grade preset: {name}")
    g = {**PRESETS[name], **settings}
    for key, (default, low, high) in LIMITS.items():
        g[key] = number(g.get(key, default), low, high, key)
    for key in CURVES.keys() & g.keys():
        g[key] = points(g[key])
    return g


def tone_curve(g):
    # Approximate SDR gamma 2.2. Shadow and highlight weights peak near 25% and 75%.
    gain = 2 ** (g["exposure"]/2.2)
    result = []
    for i in range(65):
        x = i/64
        v = min(1, x*gain)
        delta = v*(1-v)*2 * (g["shadows"]*(1-v)**3 + g["highlights"]*v**3)
        y = min(1, max(0, .5 + (v+delta-.5)*g["contrast"]))
        result.append(f"{x:.7f}/{y:.7f}")
    return " ".join(result)


def prepare_cube(source, dest):
    """Validate a plain SDR 3D table and pass only its numeric rows to FFmpeg."""
    if source.suffix.lower() != ".cube" or source.stat().st_size > 64*1024**2:
        raise ValueError("Choose a local .cube LUT of at most 64 MiB")
    size, count = 0, 0
    bounds = {}
    numeric = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
    with source.open(encoding="utf-8-sig") as src, dest.open("x", encoding="ascii") as out:
        for i, line in enumerate(src, 1):
            fields = line.partition("#")[0].split()
            if not fields or (not count and fields[0] == "TITLE"):
                continue
            if fields[0] == "LUT_3D_SIZE" and not size:
                if len(fields) != 2 or not re.fullmatch(r"[0-9]{1,3}", fields[1]):
                    raise ValueError("Invalid LUT_3D_SIZE")
                size = int(fields[1])
                if not 2 <= size <= 128:
                    raise ValueError("LUT_3D_SIZE must be 2 to 128")
                print("LUT_3D_SIZE", size, file=out)
                continue
            domain = fields[0] in ("DOMAIN_MIN", "DOMAIN_MAX")
            row = fields[1:] if domain else fields
            if (len(row) != 3 or any(len(v) > 40 or not numeric.fullmatch(v) or
                                     not -65504 <= float(v) <= 65504 for v in row)):
                raise ValueError(f"Invalid .cube row {i}. Use an RGB 3D table.")
            if domain:
                if count or fields[0] in bounds:
                    raise ValueError("Invalid .cube domain header")
                bounds[fields[0]] = tuple(map(float, row))
                continue
            if not size or count >= size**3:
                raise ValueError("Check LUT_3D_SIZE and row count")
            if not count:
                low = bounds.get("DOMAIN_MIN", (0,)*3)
                high = bounds.get("DOMAIN_MAX", (1,)*3)
                if not all(a < b for a, b in zip(low, high)):
                    raise ValueError("Check .cube domain limits")
                print("DOMAIN_MIN", *low, file=out)
                print("DOMAIN_MAX", *high, file=out)
            print(*row, file=out)
            count += 1
        if not size or count != size**3:
            raise ValueError("Incomplete 3D .cube table")


def grade_filter(settings, scratch, root):
    """Build a bounded RGB pipeline. Run FFmpeg with scratch as its working directory."""
    g = normalize(settings)
    chain = ["format=gbrp16le"]
    if g["temperature"] or g["tint"]:
        # Opposing red/blue (warm/cool) and green/magenta gains.
        t, m = .28*g["temperature"], .18*g["tint"]
        chain.append(f"colorchannelmixer=rr={1+t+m}:gg={1-m}:bb={1-t+m}")
    if g["exposure"] or g["contrast"] != 1 or g["shadows"] or g["highlights"]:
        chain.append(f"curves=master='{tone_curve(g)}'")
    curves = [f"{channel}='{g[key]}'" for key, channel in CURVES.items() if key in g]
    if curves:
        chain.append("curves="+":".join(curves))
    if g["saturation"] != 1:
        s = g["saturation"]
        # Mix each RGB channel with the same Rec.709 luma.
        matrix = [f"{dst}{src}={(1-s)*luma + (s if src == dst else 0):.7f}"
                  for dst in "rgb" for src, luma in zip("rgb", (.2126, .7152, .0722))]
        chain.append("colorchannelmixer="+":".join(matrix))
    if "lut" in g:
        lut = local(Path(root) / g["lut"])
        # A caller-supplied filename must never be parsed as a filter expression.
        prepare_cube(lut, scratch/"look.cube")
        lookup = "lut3d=file=look.cube:interp=tetrahedral"
        mix = g["lut_mix"]
        if mix == 1:
            chain.append(lookup)
        elif mix:
            chain.append(f"split[base][table];[table]{lookup}[mapped];"
                         f"[mapped][base]blend=all_opacity={mix:.7f}")
    if g["distortion"]:
        chain.append(f"lenscorrection=k1={g['distortion']:.7f}:i=bilinear")
    if g["vignette"]:
        chain.append(f"vignette=angle={g['vignette'] * math.pi / 3:.7f}:dither=0")
    if g["grain"]:
        # Generate new noise on the luminance plane of each frame. Leave chroma alone.
        amount = max(1, round(60 * g["grain"]))
        chain.extend(["scale=out_color_matrix=bt709", "format=yuv444p",
                      f"noise=c0s={amount}:c0_seed=29:c0f=t+u",
                      "scale=in_color_matrix=bt709", "format=gbrp"])
    return ",".join(chain)


def process(source, out, settings, root, at=None):
    """Produce a side-by-side PNG when at is specified, or a full MP4 otherwise."""
    source = local(source)
    info = media_info(source)
    out = Path(out).expanduser().absolute()
    if info["kind"] != "video":
        raise ValueError("Choose a video input")
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a new file: {out}")
    if out.suffix.lower() != (".png" if at is not None else ".mp4"):
        raise ValueError("Use .png for preview and .mp4 for apply")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        scratch = Path(temp)
        chain = grade_filter(settings, scratch, root)
        target = scratch/("comparison.png" if at is not None else "graded.mp4")
        cmd = FF + ["-xerror", "-filter_complex_threads", "2", "-protocol_whitelist", "file"]
        if at is not None:
            if not math.isfinite(at) or not 0 <= at < info["duration"]:
                raise ValueError("Choose a preview time inside the clip")
            cmd += ["-ss", str(at)]
        cmd += ["-i", str(source)]
        if at is not None:
            graph = ("[0:V:0]format=gbrp16le,split[before][in];"
                     f"[in]{chain}[after];[before][after]hstack=inputs=2,format=rgb24[v]")
            cmd += ["-filter_complex", graph, "-map", "[v]", "-frames:v", "1", "-an"]
        else:
            chain += ",scale=out_color_matrix=bt709,format=yuv420p,pad=ceil(iw/2)*2:ceil(ih/2)*2"
            cmd += ["-map", "0:V:0", "-map", "0:a:0?", "-filter_threads", "2", "-vf", chain,
                    "-c:v", "libx264", "-crf", "16", "-preset", "veryfast", "-colorspace", "bt709",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
        result = subprocess.run(cmd + ["-map_metadata", "-1", str(target)], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        if result.returncode or not target.is_file() or not target.stat().st_size:
            raise ValueError(result.stderr[-1200:] or "No frame found at that time")
        if at is None:
            rendered = media_info(target)
            if info["audio"] != rendered["audio"] or abs(rendered["duration"]-info["duration"]) > .1:
                raise ValueError("Unexpected streams or duration in graded media")
        os.link(target, out)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preview", "apply"])
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", "-o", required=True, type=Path)
    parser.add_argument("--at", type=float, help="Preview time in seconds (default 0)")
    parser.add_argument("--settings", type=Path, help="JSON controls, overridden by explicit flags")
    parser.add_argument("--preset", choices=PRESETS)
    parser.add_argument("--lut", type=Path)
    for key in CURVES:
        parser.add_argument("--"+key, help="Curve points, e.g. '0/0 0.5/0.55 1/1'")
    for key, (default, low, high) in LIMITS.items():
        parser.add_argument("--"+key.replace("_", "-"), type=float,
                            help=f"{low} to {high}, default {default}")
    args = parser.parse_args()
    if args.action == "apply" and args.at is not None:
        parser.error("--at is for previews only")
    try:
        g, root = {}, Path.cwd()
        if args.settings:
            path = local(args.settings)
            g, root = json.loads(path.read_text(encoding="utf-8")), path.parent
            if not isinstance(g, dict):
                raise ValueError("Expected a JSON object")
        for key in [*LIMITS, *CURVES, "preset"]:
            if getattr(args, key) is not None:
                g[key] = getattr(args, key)
        if args.lut:
            g["lut"] = str(local(args.lut))
        print(process(args.source, args.out, g, root, (args.at or 0) if args.action == "preview" else None))
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
