"""Find repeated lines and assemble a first cut using transcript and audio quality cues."""
import argparse
from array import array
from difflib import SequenceMatcher
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from captions import FPS, read_srt
from project import media_info, portable, validate
from reel import dimensions, local

WINDOW = 40  # observations per second
FILLERS = {"um", "uh", "umm", "erm", "ээ", "эм", "эээ", "ммм"}
NEGATIONS = {"не", "нет", "без", "ни", "никогда", "no", "not", "never", "without"}


def measure(path):
    """Stream mono PCM, keeping only block RMS and the clipped sample fraction."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
               "-i", str(path), "-map", "0:a:0", "-af", "aresample=16000:async=1:first_pts=0",
               "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"]
    levels = []
    with tempfile.TemporaryFile() as log, subprocess.Popen(command, stdout=subprocess.PIPE,
                                                           stderr=log) as decoder:
        while True:
            block = decoder.stdout.read(2*16000//WINDOW)
            if not block:
                break
            pcm = array("h", block)
            if sys.byteorder == "big":
                pcm.byteswap()
            rms = math.sqrt(sum(x*x for x in pcm)/len(pcm))
            clipped = sum(abs(x) >= 32500 for x in pcm)/len(pcm)
            levels.append((20*math.log10(max(1, rms)/32768), clipped))
        if decoder.wait() or not levels:
            raise ValueError(f"No usable audio in {path.name}")
    return levels


def words(text):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?", text.casefold().replace("ё", "е"))


def similarity(a, b):
    """Only collapse close alternatives. Keep changes to digits and negation separate."""
    def protected(tokens):
        return [w for w in tokens if any(c.isdigit() for c in w) or w in NEGATIONS
                or w.endswith(("n't", "n’t"))]
    if not a or not b or protected(a) != protected(b):
        return 0
    if a == b:
        return 1
    short, long = sorted([a, b], key=len)
    if len(short) < 3:
        return 0
    if short == long[:len(short)] and len(short) >= len(long)/2:
        return .9
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def score(levels, floor, start, end, text):
    blocks = levels[start*WINDOW//FPS:math.ceil(end*WINDOW/FPS)]
    if not blocks:
        raise ValueError("Transcript extends past the audio track")
    energy = sorted(e for e, _ in blocks)
    speech = energy[int(len(energy)*.8)]
    gate = max(-51, speech-18)
    pauses = sum(e < gate for e in energy)/len(energy)
    clipped = sum(c for _, c in blocks)/len(blocks)
    tokens = words(text)
    clean = [t for t in tokens if t not in FILLERS]
    count = len(tokens)-len(clean)
    # This is a relative ranking within a set of similar lines, not a speech model.
    value = (75 - abs(speech+18)*.9 - 34*pauses - min(45, 600*clipped)
             + min(30, max(0, speech-floor))*.55 - 6*count
             - (8 if text.endswith(("…", "...", "—")) else 0))
    metrics = dict(voiceDb=round(speech, 1), pauseFraction=round(pauses, 3),
                   clipFraction=round(clipped, 4), fillers=count)
    return clean, value, metrics


def read_lines(video, transcript, args):
    path = local(video)
    meta = media_info(path)
    if meta["kind"] != "video" or not meta["audio"]:
        raise ValueError(f"Expected video with sound in {path.name}")
    limit = round(meta["duration"]*FPS)
    groups = []
    for a, b, text in read_srt(local(transcript)):
        if not text or b > limit+1 or (groups and a < groups[-1][-1][1]) or a >= limit:
            raise ValueError(f"Check transcript order and timing for {path.name}")
        split = not groups or args.cue_lines
        if not split:
            previous = groups[-1][-1]
            split = (a-previous[1] >= args.gap*FPS or
                     re.search(r'[.?!…]["»”]*$', previous[2]))
        if split:
            groups.append([])
        groups[-1].append((a, min(limit, b), text))
    if not groups:
        raise ValueError("Empty transcript")
    levels = measure(path)
    floor = sorted(e for e, _ in levels)[len(levels)//10]
    pad = round(args.pad*FPS)
    lines = []
    for i, group in enumerate(groups):
        a, b = group[0][0], group[-1][1]
        left = (groups[i-1][-1][1]+a)//2 if i else 0
        right = (groups[i+1][0][0]+b)//2 if i+1 < len(groups) else limit
        text = " ".join(c[2] for c in group)
        tokens, quality, metrics = score(levels, floor, a, b, text)
        lines.append(dict(path=path, text=text, words=tokens, quality=quality, metrics=metrics,
                          start=max(a-pad, left), end=min(b+pad, right), cues=group))
    return meta, lines


def assemble(args):
    meta, lines = read_lines(args.video, args.srt, args)
    width, height = dimensions(meta, args.size)
    groups = []
    for line in lines:
        if (groups and line["start"]-groups[-1][-1]["end"] <= FPS*args.window
                and similarity(groups[-1][0]["words"], line["words"]) >= args.threshold):
            groups[-1].append(line)
        else:
            groups.append([line])
    # Other recordings contribute replacements only, preserving the primary script order.
    lookup = {}
    for i, group in enumerate(groups):
        for word in group[0]["words"]:
            lookup.setdefault(word, set()).add(i)
    for video, transcript in args.alternate:
        _, replacements = read_lines(video, transcript, args)
        cursor = 0
        for line in replacements:
            targets = {i for word in line["words"] for i in lookup.get(word, ()) if i >= cursor}
            best = max(((similarity(groups[i][0]["words"], line["words"]), -i)
                        for i in targets), default=(0, 0))
            if best[0] >= args.threshold:
                cursor = -best[1]
                groups[cursor].append(line)
    clips, review, at = [], [], 0
    root = args.out.parent.resolve()
    for i, group in enumerate(groups):
        longest = max(len(line["words"]) for line in group)
        def rating(line):
            return line["quality"] - min(35, 10*(longest-len(line["words"])))
        chosen = max(group, key=rating)
        first = chosen["start"]
        duration = chosen["end"]-first
        clips.append(dict(id=f"take-{i}", kind="video", path=str(chosen["path"]), fit="contain",
                          at=at/FPS, track=0, offset=first/FPS, duration=duration/FPS))
        if args.captions:
            for j, (a, b, text) in enumerate(chosen["cues"]):
                clips.append(dict(id=f"subtitle-{i}-{j}", kind="text", track=1, caption=True,
                                  text=text, at=(at+a-first)/FPS, duration=(b-a)/FPS, y=.7,
                                  fontSize=max(1, round(min(width*.07, height*.085)))))
        review.append(dict(id=f"take-{i}", candidates=[
            dict(selected=c is chosen, text=c["text"], file=os.path.relpath(c["path"], root),
                 start=c["start"]/FPS, end=c["end"]/FPS, score=round(rating(c), 2), **c["metrics"])
            for c in group]))
        at += duration
    project = dict(version=2, fps=FPS, name="Selected takes", width=width, height=height,
                   clips=clips, takeReview=review)
    validate(project, root)
    return portable(project, root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("srt", type=Path)
    parser.add_argument("--alternate", action="append", nargs=2, default=[], type=Path,
                        metavar=("VIDEO", "SRT"), help="Other recordings in the same script order")
    parser.add_argument("--cue-lines", action="store_true", help="Treat each SRT cue as one line")
    parser.add_argument("--captions", action="store_true", help="Keep retimed editable subtitles")
    parser.add_argument("--threshold", type=float, default=.82, help="Match threshold, 1 for exact")
    parser.add_argument("--gap", type=float, default=.55, help="Pause between sentences, seconds")
    parser.add_argument("--window", type=float, default=25, help="Maximum gap between retakes")
    parser.add_argument("--pad", type=float, default=.12, help="Retain seconds before and after each line")
    parser.add_argument("--size", default="source")
    parser.add_argument("--out", "-o", type=Path, required=True)
    args = parser.parse_args()
    if not (.6 <= args.threshold <= 1 and 0 <= args.pad <= 5 and 0 <= args.window <= 86400
            and 0 < args.gap <= 60 and args.out.suffix.lower() == ".json"):
        parser.error("Check the threshold (0.6–1), gap (0–60), window (0–86400), pad (0–5) and JSON output")
    try:
        project = assemble(args)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(project, file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(json.dumps(dict(project=str(args.out), lines=len(project["takeReview"]),
                              alternatives=sum(len(g["candidates"])-1 for g in project["takeReview"]))))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
