"""Place a local recording at a marker or a time without shifting existing clips."""
import argparse
import json
import math
import os
from pathlib import Path

from project import frames, media_info, number, validate


def place(source, audio, output, at=None, marker=None, gain=-6, role="effect"):
    source = source.expanduser().resolve(strict=True)
    file = audio.expanduser().resolve(strict=True)
    output = output.expanduser().absolute()
    if output.suffix.lower() != ".json":
        raise ValueError("Choose a new project JSON file")
    raw = json.loads(source.read_text(encoding="utf-8"))
    data = validate(raw, source.parent, allow_empty=True)
    if marker is not None:
        hits = [m for m in data.get("markers", []) if m["label"] == marker]
        if len(hits) != 1 or at is not None:
            raise ValueError("Supply exactly one matching marker, or use --at")
        at = hits[0]["at"]
    at = number(0 if at is None else at, 0, 86400, "at")
    gain = number(gain, -80, 6, "gain")
    meta = media_info(file)
    if meta["kind"] != "audio":
        raise ValueError("Choose a local audio file")
    fps = data["fps"]
    at = frames(at, fps)
    duration = max(1/fps,frames(meta["duration"], fps))
    occupied = {c["track"] for c in data["clips"] if c["at"] < at+duration and c["at"]+c["duration"] > at}
    occupied.update(int(n) for n in data.get("trackSettings", {}))
    occupied.update(c["track"] for c in data["clips"] if c["kind"] != "audio")
    track = next((i for i in range(32) if i not in occupied), None)
    if track is None:
        raise ValueError("Free a track before inserting another recording")
    ids = {c["id"] for c in data["clips"]}
    ident = next(f"{role}-{i}" for i in range(len(ids)+1) if f"{role}-{i}" not in ids)
    for c, normalized in zip(raw["clips"],data["clips"]):
        if normalized.get("path"):
            c["path"] = os.path.relpath(normalized["path"],output.parent.resolve())
    cue = dict(id=ident,kind="audio",path=os.path.relpath(file,output.parent.resolve()),
               at=at,duration=duration,track=track,volume=math.pow(10,gain/20))
    if role == "voice":
        cue["role"] = "voice"
    raw["clips"].append(cue)
    output.parent.mkdir(exist_ok=True,parents=True)
    validate(raw,output.parent.resolve())
    with output.open("x",encoding="utf-8") as f:
        json.dump(raw,f,indent=2,ensure_ascii=False,allow_nan=False)
        f.write("\n")
    return cue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("audio",type=Path)
    when = parser.add_mutually_exclusive_group()
    when.add_argument("--at",type=float)
    when.add_argument("--marker")
    parser.add_argument("--role",choices=("effect","voice"),default="effect")
    parser.add_argument("--gain",type=float,default=-6,help="Gain in dB")
    parser.add_argument("--out","-o",type=Path,required=True,dest="output")
    args = parser.parse_args()
    try:
        print(json.dumps(place(**vars(args)),ensure_ascii=False))
    except (OSError,ValueError,TypeError,KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
