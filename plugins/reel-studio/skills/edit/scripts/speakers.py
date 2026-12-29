"""Estimate anonymous speaker turns from a recording and its timed words or SRT."""
import argparse
import array
import bisect
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
from operator import mul
from pathlib import Path

from captions import FPS, read_srt, write_srt
from project import media_info, validate

RATE = 4000
COLORS = ("#FFFFFF", "#77EBC6", "#FFCA65", "#B6C8FF", "#FFA4C9", "#8FE8FF", "#E0ADFF", "#CCF587")


def entries(path, duration, labeled):
    if path.suffix.lower() == ".srt":
        rows = [dict(start=a/FPS, end=b/FPS, text=text) for a, b, text in read_srt(path)]
    else:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected timed words or SRT captions")
    last, pending, result = 0, [], []
    for row in rows:
        a, b = row["start"], row["end"]
        if (type(a) not in (int, float) or type(b) not in (int, float)
                or not last <= a <= b <= duration + 1/FPS):
            raise ValueError("Check caption times, order and recording duration. Overlap is unsupported.")
        if not isinstance(row["text"], str) or not row["text"].strip():
            raise ValueError("Each item needs text")
        row["text"] = " ".join(row["text"].split())
        row["end"] = min(duration, b)
        if labeled and (type(row.get("speaker")) is not int or not 1 <= row["speaker"] <= 8):
            raise ValueError("For --use-labels every item needs an integer speaker from 1 to 8")
        # Whisper can attach punctuation or a clipped final token to a zero-length interval.
        if a >= row["end"]:
            if labeled:
                raise ValueError("Corrected cues need a positive duration")
            if result:
                result[-1]["text"] += " " + row["text"]
            else:
                pending.append(row["text"])
        else:
            row["text"] = " ".join(pending + [row["text"]])
            pending.clear()
            result.append(row)
        last = b
    if not result:
        raise ValueError("No cues with a positive duration")
    return result


def voice(frame):
    """Estimate fundamental frequency and short-lag timbre from a 50 ms window."""
    # The low cut was already applied when decoding. Ignore silence and unvoiced sounds.
    energy = [0]
    for x in frame:
        energy.append(energy[-1]+x*x)
    if energy[-1] < len(frame)*32**2:
        return None
    corr = [1.]
    for lag in range(1, 61):
        norm = math.sqrt(energy[-lag-1]*(energy[-1]-energy[lag]))
        corr.append(sum(map(mul, frame[lag:], frame[:-lag]))/max(1., norm))
    peaks = [i for i in range(10, 60) if corr[i-1] < corr[i] >= corr[i+1]]
    if not peaks or max(corr[i] for i in peaks) < .57:
        return None
    # Prefer the earliest comparable peak to avoid reporting a pitch an octave too low.
    threshold = max(corr[i] for i in peaks)*.92
    lag = next(i for i in peaks if corr[i] >= threshold)
    return [math.log2(RATE/lag)] + [.17*x for x in corr[1:7]]


def features(source, rows):
    """Stream audio once and retain at most one second of observations per cue."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
               "-i", str(source), "-map", "0:a:0", "-ac", "1",
               "-af", f"aresample={RATE}:async=1:first_pts=0,highpass=f=65",
               "-ar", str(RATE), "-f", "s16le", "pipe:1"]
    result = []
    with tempfile.TemporaryFile() as logs, subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=logs) as ff:
        offset = 0

        def advance(end):
            nonlocal offset
            while offset < end:
                data = ff.stdout.read(2*min(end-offset, 10*RATE))
                if not data:
                    raise ValueError("Transcript extends past decoded audio")
                offset += len(data)//2

        try:
            for row in rows:
                start, end = round(row["start"]*RATE), round(row["end"]*RATE)
                vectors = []
                step = max(200, (end-start)//20)
                for pos in range(start, end-199, step):
                    advance(pos)
                    data = ff.stdout.read(400)
                    offset += len(data)//2
                    if len(data) < 400:
                        break
                    samples = array.array("h", data)
                    if sys.byteorder == "big":
                        samples.byteswap()
                    item = voice(samples.tolist())
                    if item:
                        vectors.append(item)
                result.append(tuple(map(statistics.median, zip(*vectors))) if vectors else None)
            while ff.stdout.read(65536):
                pass
            if ff.wait():
                logs.seek(0)
                raise ValueError(logs.read(500).decode(errors="replace") or "Cannot decode audio")
        finally:
            if ff.poll() is None:
                ff.kill()
    return result


def estimate(rows, vectors, count):
    """Deterministic clustering of cue features. Missing cues borrow a nearby turn."""
    valid = [i for i, v in enumerate(vectors) if v]
    if not valid:
        raise ValueError("No voiced windows. Check the recording and caption timing.")
    points = [vectors[i] for i in valid]
    centers = [tuple(map(statistics.median, zip(*points)))]
    for _ in range(count):
        for _ in range(20):
            indices = [min(range(len(centers)), key=lambda j: math.dist(v, centers[j])) for v in points]
            groups = [[] for _ in centers]
            for i, v in zip(indices, points):
                groups[i].append(v)
            updated = [tuple(map(statistics.mean, zip(*g))) if g else c
                       for g, c in zip(groups, centers)]
            if updated == centers:
                break
            centers = updated
        if len(centers) == count:
            break
        spread = [min(math.dist(v, c) for c in centers) for v in points]
        if max(spread) < .08:
            break
        centers.append(points[spread.index(max(spread))])
    names = {}
    for i, index in zip(valid, indices):
        rows[i]["speaker"] = names.setdefault(index, len(names)+1)
    for i, vector in enumerate(vectors):
        if not vector:
            pos = bisect.bisect_left(valid, i)
            neighbours = valid[max(0, pos-1):pos+1]
            near = min(neighbours, key=lambda n: max(rows[i]["start"]-rows[n]["end"],
                                                   rows[n]["start"]-rows[i]["end"]))
            rows[i]["speaker"] = rows[near]["speaker"]
            rows[i]["inferred"] = True


def phrases(rows, frames):
    grouped = []
    for row in rows:
        a, b = round(row["start"]*FPS), min(frames, round(row["end"]*FPS))
        speaker, text = row["speaker"], row["text"]
        if grouped:
            x, y, previous, line = grouped[-1]
            if (previous == speaker and a-y < .38*FPS and b-x <= 3*FPS and
                    len(line)+len(text) <= 42 and not line.endswith((".", "!", "?", "…"))):
                grouped[-1] = (x, max(y, b), speaker, line+" "+text)
                continue
            a = max(a, y)
        if a >= frames:
            raise ValueError("Not enough frames for the final caption. Combine short words.")
        grouped.append((a, max(a+1, b), speaker, text))
    return grouped


def save(source, media, rows, out):
    length = round(media["duration"]*FPS)
    cues = phrases(rows, length)
    clips = [dict(id="source", kind=media["kind"], track=0, at=0, duration=length/FPS,
                  path=str(source), fit="contain")]
    for i, (start, end, speaker, text) in enumerate(cues):
        clips.append(dict(id=f"voice-{speaker}-{i}", kind="text", track=speaker,
                          at=start/FPS, duration=(end-start)/FPS, text=f"S{speaker} · {text}",
                          color=COLORS[speaker-1], caption=True, y=.73, fontSize=68))
    project = dict(version=2, name="Speaker captions", width=1080, height=1920, fps=FPS, clips=clips)
    validate(project, out)
    clips[0]["path"] = os.path.relpath(source, out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        target = Path(tmp)/"output"
        target.mkdir()
        for name, value in [("speakers", rows), ("project", project)]:
            (target/(name+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n",
                                                encoding="utf-8")
        for index in sorted({cue[2] for cue in cues}):
            write_srt([(a, b, text) for a, b, s, text in cues if s == index], target/f"speaker-{index}.srt")
        write_srt([(a, b, f"S{s} · {text}") for a, b, s, text in cues], target/"captions.srt")
        target.rename(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Local video or audio with speech")
    parser.add_argument("transcript", type=Path, help="Timed words JSON or UTF-8 SRT")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--speakers", type=int, default=2, choices=range(1, 9), help="Expected voices (default 2)")
    mode.add_argument("--use-labels", action="store_true", help="Use corrected speaker numbers in JSON")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        out = args.out.expanduser().absolute()
        if out.exists() or out.is_symlink():
            raise ValueError("Choose a fresh output directory")
        source = args.source.expanduser().resolve(strict=True)
        media = media_info(source)
        if not media["audio"] or media["kind"] not in ("audio", "video"):
            raise ValueError("An audio track is required")
        rows = entries(args.transcript.expanduser(), media["duration"], args.use_labels)
        if not args.use_labels:
            estimate(rows, features(source, rows), args.speakers)
            print("Estimated voice groups. Check each label before delivery.", file=sys.stderr)
        save(source, media, rows, out.resolve())
        print(out/"project.json")
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
