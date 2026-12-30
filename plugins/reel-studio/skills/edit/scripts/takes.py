"""Find repeated lines and rank takes using speech, picture and optional head pose cues."""
import argparse
from array import array
from difflib import SequenceMatcher
import json
import math
import os
from pathlib import Path
import re
from statistics import fmean
import subprocess
import sys
import tempfile
import unicodedata

from captions import FPS, read_srt, remap
from project import FRAME_RATES, media_info, number, portable, validate
from reel import FF, dimensions, local
from take_voice import DELIVERIES, rank as rank_delivery

WINDOW = 40  # observations per second
QUIET_DB = -48
MIN_SILENCE = .35
FILLERS = {"um", "uh", "umm", "erm", "ээ", "эм", "эээ", "ммм"}
NEGATIONS = {"не", "нет", "без", "ни", "никогда", "no", "not", "never", "without"}


def pose_worker(folder):
    """Build the optional Vision helper once per edit, entirely in temporary storage."""
    if sys.platform != "darwin":
        return None
    worker = Path(folder)/"pose"
    try:
        subprocess.run(["xcrun", "swiftc", "-j", "1", Path(__file__).with_name("vision_stream.swift"),
                        Path(__file__).with_suffix(".swift"), "-o", worker],
                       capture_output=True, check=True, timeout=90)
        return worker
    except (OSError, subprocess.SubprocessError):
        return None


def pose_metrics(rows):
    """Vision rows contain a prominent face's center, size, yaw and optional pitch in degrees."""
    heads = [row[0] for row in rows if row]
    metrics = dict(poseSamples=len(heads))
    if heads:
        metrics["meanAbsYawDeg"] = round(fmean(abs(h[4]) for h in heads), 2)
        pitches = [abs(h[5]) for h in heads if len(h) > 5]
        if pitches:
            metrics["meanAbsPitchDeg"] = round(fmean(pitches), 2)
        front = sum(abs(h[4]) <= 20 and (len(h) == 5 or abs(h[5]) <= 20) for h in heads)
        metrics["frontFraction"] = round(front/len(heads), 3)
    # Measure in face widths/heights. Never bridge gaps in detection.
    shifts = [math.hypot((b[0]-a[0])/a[2], (b[1]-a[1])/a[3])
              for old, new in zip(rows, rows[1:]) for a in old for b in new]
    if shifts:
        metrics["headMotion"] = round(fmean(shifts), 4)
    return metrics


def picture_metrics(raw, width, height):
    from PIL import Image, ImageChops, ImageFilter, ImageStat
    size = width*height*3
    detail, dark, bright, light, changes = [], [], [], [], []
    previous = None
    laplacian = ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=128)
    for pos in range(0, len(raw), size):
        image = Image.frombytes("RGB", (width, height), raw[pos:pos+size]).convert("L")
        # Exclude Pillow's unfiltered one-pixel border from the focus estimate.
        edges = image.filter(laplacian).crop((1, 1, width-1, height-1))
        detail.append(ImageStat.Stat(edges).stddev[0])
        hist = image.histogram()
        light.append(ImageStat.Stat(image).mean[0])
        dark.append(sum(hist[:9])/(width*height))
        bright.append(sum(hist[247:])/(width*height))
        thumb = image.resize((48, 48))
        if previous is not None:
            delta = ImageChops.difference(thumb, previous)
            changes.append(ImageStat.Stat(delta).mean[0]/255)
        previous = thumb
    return dict(samples=len(detail), sharpness=round(fmean(detail), 2),
                meanLuma=round(fmean(light), 2), shadowFraction=round(fmean(dark), 4),
                highlightFraction=round(fmean(bright), 4),
                frameChange=round(fmean(changes), 4) if changes else None)


def inspect_take(line, worker):
    """Sample only the span of speech, excluding edit handles and neighboring takes."""
    start, stop = line["cues"][0][0], line["cues"][-1][1]
    length = stop-start
    count = min(12, math.ceil(4*length/FPS))
    meta = media_info(line["path"])
    ratio = 384/max(meta["width"], meta["height"])
    width, height = (max(4, round(meta[k]*ratio)) for k in ("width", "height"))
    command = FF + ["-ss", str(start/FPS), "-t", str(length/FPS), "-protocol_whitelist", "file",
                    "-i", str(line["path"]), "-map", "0:V:0", "-an", "-frames:v", str(count),
                    "-vf", f"fps={count*FPS}/{length}:start_time=0,scale={width}:{height}",
                    "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    raw = subprocess.run(command, capture_output=True, check=True, timeout=60).stdout
    if len(raw) != count*width*height*3:
        raise ValueError("Incomplete picture sample")
    metrics = picture_metrics(raw, width, height)
    if worker:
        try:
            result = subprocess.run([worker, str(width), str(height)], input=raw,
                                    capture_output=True, check=True, timeout=30)
            rows = [json.loads(row) for row in result.stdout.splitlines()]
            if len(rows) == count:
                metrics.update(pose_metrics(rows))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass  # The picture measurements are still usable.
    return metrics


def visual_penalty(m, use_pose, use_motion, use_head_motion):
    """Soft thresholds with bounded influence, even on a completely black take."""
    def unit(n):
        return min(1, max(0, n))
    blur = unit(1-m["sharpness"]/14)
    clipping = unit((m["shadowFraction"]+m["highlightFraction"]-.15)/.55)
    exposure = max(clipping, unit((abs(m["meanLuma"]-127.5)-85)/40))
    change = unit((m["frameChange"]-.09)/.18) if use_motion else 0
    turned = 1-m["frontFraction"] if use_pose else 0
    jump = unit((m["headMotion"]-.20)/.45) if use_head_motion else 0
    return round(3*blur + 4*exposure + 1.5*change + 3*turned + jump, 3)


def rank_visual(groups, mode):
    alternatives = [group for group in groups if len(group) > 1]
    if mode == "off" or not alternatives:
        return
    with tempfile.TemporaryDirectory() as folder:
        worker = pose_worker(folder) if mode == "auto" else None
        for group in alternatives:
            try:
                rows = [inspect_take(line, worker) for line in group]
            except (ImportError, OSError, ValueError, subprocess.SubprocessError):
                # Missing samples must never give an alternative an unfair advantage.
                for line in group:
                    line["metrics"]["visual"] = dict(status="incomplete", penalty=0)
                continue
            pose = all(m.get("poseSamples", 0) >= max(2, m["samples"]/2) for m in rows)
            motion = all(m["frameChange"] is not None for m in rows)
            head = pose and all("headMotion" in m for m in rows)
            for line, m in zip(group, rows):
                m.update(status="pose" if pose else "frames", motionUsed=motion, headMotionUsed=head,
                         penalty=visual_penalty(m, pose, motion, head))
                line["metrics"]["visual"] = m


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


def _take_similarity(a, b, delivery):
    # Ordinary word tokenisation discards signs and currency. Never let an
    # optional delivery preference substitute a different numerical claim.
    def figures(line):
        text = line["text"].replace("−", "-")
        if not any(c.isdigit() for c in text):
            return []
        parts = re.findall(r"\d+(?:[.,]\d+)*|[^\w\s]", text)
        return [part for part in parts if part[0].isdigit() or part in ("+", "-", "%", "‰")
                or unicodedata.category(part[0]) == "Sc"]
    if delivery != "off" and figures(a) != figures(b):
        return 0
    return similarity(a["words"], b["words"])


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


def protected_speech(groups, word_path):
    """Keep entire cues unless their source words account for the full spoken text."""
    if word_path is None:
        return [[(a, b) for a, b, _ in group] for group in groups]
    from karaoke import read_words
    timings = read_words(json.loads(local(word_path).read_text(encoding="utf-8-sig")))
    result, index = [], 0
    for group in groups:
        spans = []
        for a, b, text in group:
            tokens, expected = [], words(text)
            while index < len(timings):
                item = timings[index]
                start = math.floor(item["start"]*FPS)
                end = math.ceil(item["end"]*FPS)
                # The next cue's first word can round up to a shared boundary.
                if start > b or (start >= b-1 and tokens == expected):
                    break
                # SRT timestamps are rounded to the closest frame. Round word
                # boundaries outwards, including a frame for zero-length tokens.
                if start < a-1 or end > b+1:
                    raise ValueError(f"Check word timing against the source SRT at {a/FPS:.2f}s")
                start = min(start, b-1)
                spans.append((start, max(start+1, end)))
                tokens.extend(words(item["text"]))
                index += 1
            if not tokens or tokens != expected:
                raise ValueError(f"Word text does not match the source SRT at {a/FPS:.2f}s")
        result.append(spans)
    if index != len(timings):
        raise ValueError("Extra words beyond the source SRT")
    return result


def _quiet_gaps(levels, speech, fps, minimum, pad):
    """Cut only whole quiet frames between protected spans, never unknown audio."""
    cuts = []
    if not speech:
        return cuts
    windows = math.ceil(minimum*WINDOW-1e-9)
    previous = speech[0][1]
    for start, end in speech[1:]:
        first = math.ceil(previous*WINDOW/fps)
        stop = min(len(levels), start*WINDOW//fps)
        run = first
        for block in range(first, stop+1):
            if block < stop and levels[block][0] <= QUIET_DB:
                continue
            if block-run >= windows:
                left = math.ceil(run*fps/WINDOW) + pad
                right = block*fps//WINDOW - pad
                if right > left:
                    cuts.append((left, right))
            run = block+1
        previous = max(previous, end)
    return cuts


def silence_cuts(source_path, start, end, words, fps, minimum=MIN_SILENCE, pad=.1, *, levels=None):
    """Return removed source frame pairs for a passage and its source-timed words.

    All input times are in seconds. Pass measure(source_path) as levels to reuse
    the audio scan across excerpts. Words outside [start, end) are ignored.
    """
    from karaoke import read_words
    if type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError(f"Choose an integer fps from {FRAME_RATES}")
    number(start, 0, 86400, "start")
    number(end, start, 86400, "end")
    number(minimum, .1, 60, "minimum")
    number(pad, 0, 5, "pad")
    if words == []:
        return []
    spans = []
    for word in read_words(words):
        if word["start"] >= end:
            break
        if word["start"] < start and word["end"] <= start:
            continue
        a = math.floor(word["start"]*fps)
        spans.append((a, max(a+1, math.ceil(word["end"]*fps))))
    if len(spans) < 2:
        return []
    if levels is None:
        levels = measure(local(source_path))
    return _quiet_gaps(levels, spans, fps, minimum, round(pad*fps))


def read_lines(video, transcript, args, word_path=None):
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
    protected = protected_speech(groups, word_path) if getattr(args, "tight", False) else None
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
        if protected is not None:
            lines[-1]["protection"] = "words" if word_path else "cues"
            lines[-1]["cuts"] = _quiet_gaps(levels, protected[i], FPS, args.min_silence, pad)
    return meta, lines


def assemble(args):
    delivery = getattr(args, "delivery", None)
    if delivery is None:
        delivery = "off"
    if delivery not in DELIVERIES:
        raise ValueError(f"Choose delivery from {', '.join(DELIVERIES)}")
    tight = getattr(args, "tight", False)
    word_path = getattr(args, "words", None)
    alternates = getattr(args, "alternate_words", [])
    if alternates and len(alternates) != len(args.alternate):
        raise ValueError("Supply --alternate-words once per --alternate, in the same order")
    if not tight and (word_path or alternates or getattr(args, "min_silence", None) is not None):
        raise ValueError("Use --tight with --words, --alternate-words or --min-silence")
    if tight:
        if getattr(args, "min_silence", None) is None:
            args.min_silence = MIN_SILENCE
        if not .1 <= args.min_silence <= 60:
            raise ValueError("Use --min-silence between 0.1 and 60 seconds")
    meta, lines = read_lines(args.video, args.srt, args, word_path)
    width, height = dimensions(meta, args.size)
    groups = []
    for line in lines:
        if (groups and line["start"]-groups[-1][-1]["end"] <= FPS*args.window
                and _take_similarity(groups[-1][0], line, delivery) >= args.threshold):
            groups[-1].append(line)
        else:
            groups.append([line])
    # Other recordings contribute replacements only, preserving the primary script order.
    lookup = {}
    for i, group in enumerate(groups):
        for word in group[0]["words"]:
            lookup.setdefault(word, set()).add(i)
    for n, (video, transcript) in enumerate(args.alternate):
        _, replacements = read_lines(video, transcript, args, alternates[n] if alternates else None)
        cursor = 0
        for line in replacements:
            targets = {i for word in line["words"] for i in lookup.get(word, ()) if i >= cursor}
            best = max(((_take_similarity(groups[i][0], line, delivery), -i)
                        for i in targets), default=(0, 0))
            if best[0] >= args.threshold:
                cursor = -best[1]
                groups[cursor].append(line)
    visual = getattr(args, "visual", "auto")
    rank_visual(groups, visual)
    clips, review, at, removed = [], [], 0, 0
    root = args.out.parent.resolve()
    for i, group in enumerate(groups):
        longest = max(len(line["words"]) for line in group)
        def base_rating(line):
            completeness = min(35, 10*(longest-len(line["words"])))
            return line["quality"] - completeness - line["metrics"].get("visual", {}).get("penalty", 0)
        def rating(line):
            return base_rating(line) + line["metrics"].get("delivery", {}).get("adjustment", 0)
        if delivery != "off":
            decision = rank_delivery(group, delivery, FPS)
        chosen = max(group, key=rating)
        cuts = chosen.get("cuts", [])
        starts = [chosen["start"]] + [b for a, b in cuts]
        ends = [a for a, b in cuts] + [chosen["end"]]
        spans = list(zip(starts, ends))
        duration = 0
        for j, (first, last) in enumerate(spans):
            key = f"take-{i}" if not j else f"take-{i}-part-{j+1}"
            clips.append(dict(id=key, kind="video", path=str(chosen["path"]), fit="contain",
                              at=(at+duration)/FPS, track=0, offset=first/FPS, duration=(last-first)/FPS))
            duration += last-first
        if args.captions:
            for j, (a, b, text) in enumerate(remap(chosen["cues"], spans)):
                clips.append(dict(id=f"subtitle-{i}-{j}", kind="text", track=1, caption=True,
                                  text=text, at=(at+a)/FPS, duration=(b-a)/FPS, y=.7,
                                  fontSize=max(1, round(min(width*.07, height*.085)))))
        review.append(dict(id=f"take-{i}", candidates=[
            dict(selected=c is chosen, text=c["text"], file=os.path.relpath(c["path"], root),
                 start=c["start"]/FPS, end=c["end"]/FPS, score=round(rating(c), 2), **c["metrics"])
            for c in group]))
        if delivery != "off":
            decision["changed"] = chosen is not max(group, key=base_rating)
            review[-1]["delivery"] = decision
        if tight:
            review[-1].update(speechProtection=chosen["protection"],
                              silenceCuts=[dict(start=a/FPS, end=b/FPS) for a, b in cuts])
            removed += sum(b-a for a, b in cuts)
        at += duration
    project = dict(version=2, fps=FPS, name="Selected takes", width=width, height=height,
                   clips=clips, takeReview=review, takeVisualMode=visual)
    if delivery != "off":
        project["takeDeliveryMode"] = delivery
    if tight:
        project["takeSilence"] = dict(thresholdDb=QUIET_DB, minSeconds=args.min_silence,
                                      padFrames=round(args.pad*FPS), removedSeconds=removed/FPS,
                                      cuts=sum(len(g["silenceCuts"]) for g in review))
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
    parser.add_argument("--visual", choices=("auto", "frames", "off"), default="auto",
                        help="Also rank picture and head pose (auto), picture only, or skip both")
    parser.add_argument("--delivery", choices=DELIVERIES, default="off",
                        help="Prefer a measured speaking style among comparable retakes (default off)")
    parser.add_argument("--threshold", type=float, default=.82, help="Match threshold, 1 for exact")
    parser.add_argument("--gap", type=float, default=.55, help="Pause between sentences, seconds")
    parser.add_argument("--window", type=float, default=25, help="Maximum gap between retakes")
    parser.add_argument("--pad", type=float, default=.12, help="Retain seconds before and after each line")
    parser.add_argument("--tight", action="store_true",
                        help="Shorten measured silence between protected cues or words inside each take")
    parser.add_argument("--words", type=Path, help="Primary source word JSON from transcribe.py for --tight")
    parser.add_argument("--alternate-words", type=Path, action="append", default=[],
                        help="Source word JSON per --alternate, in order, for --tight")
    parser.add_argument("--min-silence", type=float,
                        help=f"Minimum quiet gap before --pad in --tight mode (default {MIN_SILENCE}s)")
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
