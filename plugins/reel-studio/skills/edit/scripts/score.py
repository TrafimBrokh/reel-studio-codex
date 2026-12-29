"""Plan an original instrumental for Sound or fit an authorized recording to an edit."""
import argparse
import json
import math
import os
import tempfile
from pathlib import Path

from mix import HZ, mix
from project import media_info, number, validate
from reel import FF, local, run
from tracks import bus


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def brief(data, prompt, duration):
    """Only share the approved description and timing, never names, media or transcripts."""
    if not prompt.strip() or len(prompt) > 1600:
        raise ValueError("Provide a concise instrumental description")
    cuts = sorted({round(c["at"], 3) for c in data["clips"] if c["kind"] in ("video", "image")
                   and 0 < c["at"] < duration})
    if duration > 180:
        raise ValueError("Use Sound's long-form workflow above 180 seconds, then apply the finished WAV")
    seconds = max(.1, math.floor(duration*10+.5)/10)
    cues = [t for t in cuts if 0 < t < seconds]
    if len(cues) > 12:
        cues = [cues[round(i*(len(cues)-1)/11)] for i in range(12)]
    description = "Original instrumental underscore, no vocals. " + prompt.strip()
    if cues:
        description += " Picture changes in seconds: " + ", ".join(map(str, cues)) + "."
    description += " Leave space for dialogue and resolve by the final frame."
    return {"seconds": seconds, "caption": {"description": description}}, cuts


def apply(raw, data, source, destination, work, duration, args):
    track = local(args.recording)
    meta = media_info(track)
    if meta["kind"] != "audio":
        raise ValueError("Choose an authorized audio recording")
    gain = number(args.gain_db, -80, 6, "gain in dB")
    fade = min(number(args.fade, 0, 60, "fade"), duration/2)
    if meta["duration"] + .11 < duration and not args.loop:
        raise ValueError("Short track. Supply the complete recording or use --loop for a loopable bed")
    occupied = {c["track"] for c in data["clips"]}
    free = next((i for i in range(32) if i not in occupied), None)
    if free is None:
        raise ValueError("Free a track before adding the score")
    out = work/"score.wav"
    samples = round(duration*HZ)
    repeat = ["-stream_loop", "-1"] if args.loop else []
    run(FF + repeat + ["-protocol_whitelist", "file", "-i", str(track), "-map", "0:a:0",
                       "-af", f"aresample={HZ},apad=whole_len={samples},atrim=end_sample={samples}",
                       "-ac", "2", "-map_metadata", "-1", "-c:a", "pcm_s16le", str(out)])
    ids = {c["id"] for c in data["clips"]}
    name = next(f"score-{i}" for i in range(1, len(ids)+2) if f"score-{i}" not in ids)
    # Validate in staging with absolute source paths, then rebase for the final folder.
    for c in raw["clips"]:
        if c["kind"] != "text":
            c["path"] = str((source.parent/c["path"]).resolve())
    raw["clips"].append(dict(id=name, track=free, kind="audio", path=out.name, at=0,
                             duration=duration, volume=10**(gain/20), fadeIn=fade, fadeOut=fade))
    normalized = validate(raw, work)
    for c in raw["clips"][:-1]:
        if c["kind"] != "text":
            c["path"] = os.path.relpath(c["path"], destination)
    save(work/"project.json", raw)
    if args.preview:
        preview = work/"mix.wav"
        if not mix(bus(normalized), preview, duck=True):
            # A muted or soloed session may have no audible tracks.
            run(FF + ["-f", "lavfi", "-i", f"anullsrc=r={HZ}:cl=stereo",
                      "-af", f"atrim=end_sample={samples}", "-c:a", "pcm_s16le", str(preview)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    plan = modes.add_parser("prepare")
    add = modes.add_parser("apply")
    for mode in (plan, add):
        mode.add_argument("project", type=Path)
        mode.add_argument("--out", "-o", type=Path, required=True)
    plan.add_argument("--prompt", required=True)
    add.add_argument("recording", type=Path)
    add.add_argument("--gain-db", type=float, default=-18)
    add.add_argument("--fade", type=float, default=.35, help="Fade time in seconds at each end")
    add.add_argument("--loop", action="store_true", help="Repeat a short, loopable recording")
    add.add_argument("--preview", action="store_true", help="Mix a ducked 48 kHz WAV for review")
    args = parser.parse_args()
    try:
        path = local(args.project)
        raw = json.loads(path.read_text(encoding="utf-8"))
        data = validate(raw, path.parent)
        duration = round(max(c["at"]+c["duration"] for c in data["clips"])*data["fps"])/data["fps"]
        target = args.out.expanduser().absolute()
        if target.exists() or target.is_symlink():
            raise ValueError("Choose a fresh output directory")
        target = target.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            work = Path(tmp)/"stage"
            work.mkdir()
            if args.action == "prepare":
                request, cuts = brief(data, args.prompt, duration)
                save(work/"request.json", request)
                save(work/"timing.json", dict(duration=duration, cuts=cuts, fps=data["fps"]))
                result = "request.json"
            else:
                apply(raw, data, path, target, work, duration, args)
                result = "project.json"
            work.rename(target)
        print(target/result)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
