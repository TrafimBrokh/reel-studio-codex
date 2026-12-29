"""Synchronize cameras by speech and alternate angles over a continuous primary track."""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

from captions import FPS, read_srt
from project import media_info, portable, validate
from reel import dimensions, local
from speaker_angles import speaker_schedule


def anchors(cues):
    """Approximate word onsets, retaining only unique words and word pairs."""
    tokens = []
    for index, (start, end, text) in enumerate(cues):
        words = re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))
        for j, word in enumerate(words):
            tokens.append((word, index, start + j * (end-start) / len(words)))
    hits = {}
    for i, (word, index, frame) in enumerate(tokens):
        keys = []
        if len(word) >= 4:
            keys.append((word,))
        if i+1 < len(tokens) and tokens[i+1][2]-frame <= 2*FPS:
            keys.append((word, tokens[i+1][0]))
        for key in keys:
            hits[key] = None if key in hits else (index, frame)
    return {key: value for key, value in hits.items() if value is not None}


def synchronize(primary, other, tolerance=.35):
    """Return secondary time minus primary time in frames, plus consensus counts."""
    left, right = anchors(primary), anchors(other)
    votes = defaultdict(list)
    for key in left.keys() & right.keys():
        i, a = left[key]
        j, b = right[key]
        votes[i, j].append(b-a)
    # Give each cue at most one vote, even if a long sentence has many words.
    pairs = sorted(votes, key=lambda pair: (-len(votes[pair]), pair))
    seen_a, seen_b, diffs = set(), set(), []
    for i, j in pairs:
        if i not in seen_a and j not in seen_b:
            seen_a.add(i)
            seen_b.add(j)
            diffs.append(median(votes[i, j]))
    if len(diffs) < 2:
        raise ValueError("Need at least two distinct matching speech cues per camera")
    center = median(diffs)
    inliers = [d for d in diffs if abs(d-center) <= tolerance*FPS]
    if len(inliers) < 2 or len(inliers)*2 <= len(diffs):
        raise ValueError("No consistent transcript offset. Check the SRT files or split the recording.")
    return round(median(inliers)), len(inliers), len(diffs)


def camera(video, srt):
    source = local(video)
    meta = media_info(source)
    if meta["kind"] != "video":
        raise ValueError(f"Expected a video for {source.name}")
    cues = list(read_srt(local(srt)))
    total = round(meta["duration"]*FPS)
    if any(end > total+FPS//2 for _, end, _ in cues):
        raise ValueError(f"Transcript exceeds {source.name}")
    return source, meta, cues, total


def assemble(args):
    source, meta, master, total = camera(args.video, args.srt)
    width, height = dimensions(meta, args.size)
    corrections = {}
    for angle, delta in args.nudge:
        number = int(angle)
        if not 1 <= number <= len(args.angle) or number in corrections:
            raise ValueError("Use each additional angle number at most once in --nudge")
        corrections[number] = round(float(delta)*FPS)
    clips = [dict(id="primary", track=0, kind="video", path=str(source), fit="contain",
                  at=0, duration=total/FPS, volume=1)]
    cameras, report = {}, []
    for number, (video, srt) in enumerate(args.angle, 1):
        path, _, other, length = camera(video, srt)
        shift, count, matches = synchronize(master, other)
        shift += corrections.get(number, 0)
        start, stop = max(0, -shift), min(total, length-shift)
        if start >= stop:
            raise ValueError(f"Angle {number} does not overlap the primary camera")
        cameras[number] = (path, shift, start, stop)
        report.append(dict(angle=number, offsetSeconds=shift/FPS, matchingCues=matches,
                           agreeingCues=count, overlap=[start/FPS, stop/FPS]))
    speaker_report = None
    if args.speakers or args.auto_speakers:
        schedule, speaker_report = speaker_schedule(args, source, meta, total, cameras)
    elif args.switch:
        schedule = sorted((round(float(a)*FPS), round(float(b)*FPS), int(n))
                          for n, a, b in args.switch)
    else:
        spacing = round(args.every*FPS)
        if spacing < 1:
            raise ValueError("Each shot must last at least one frame")
        schedule = []
        for i, at in enumerate(range(0, total, spacing)):
            n = i % (1+len(cameras))
            if n:
                _, _, start, stop = cameras[n]
                first, after = max(at, start), min(at+spacing, stop)
                if first < after:
                    schedule.append((first, after, n))
    previous = 0
    for first, after, n in schedule:
        if n not in cameras:
            raise ValueError(f"Unknown camera angle {n}")
        path, shift, start, stop = cameras[n]
        if first < previous or not start <= first < after <= stop:
            raise ValueError(f"Check switch times for angle {n} within {start/FPS:.3f}..{stop/FPS:.3f}s")
        clips.append(dict(id=f"angle-{n}-{first}", track=1, kind="video", path=str(path),
                          at=first/FPS, duration=(after-first)/FPS, offset=(first+shift)/FPS,
                          fit="cover", volume=0))
        previous = after
    if len(clips) == 1 and speaker_report is None:
        raise ValueError("No angle changes fit. Use a smaller --every interval or explicit --switch.")
    project = dict(version=2, name="Multicamera", fps=FPS, width=width, height=height,
                   clips=clips, cameraSync=report)
    if speaker_report is not None:
        project["speakerSwitch"] = speaker_report
    validate(project, args.out.parent)
    return portable(project, args.out.parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="Primary camera with the continuous audio")
    parser.add_argument("srt", type=Path, help="Transcript in primary camera time")
    parser.add_argument("--angle", nargs=2, action="append", required=True, type=Path,
                        metavar=("VIDEO", "SRT"), help="Repeat for each additional camera")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--every", type=float, default=4, help="Seconds per angle, default 4")
    mode.add_argument("--switch", nargs=3, action="append", metavar=("ANGLE", "START", "END"),
                      help="Use angle 1, 2, ... at these primary times in seconds. Repeat as needed.")
    mode.add_argument("--speakers", type=Path, metavar="JSON",
                      help="Follow speaker turns timed to the primary recording")
    mode.add_argument("--auto-speakers", type=int, choices=range(1, 9), metavar="N",
                      help="Estimate N voices (1 to 8) locally from primary audio and SRT")
    parser.add_argument("--speaker-angle", nargs=2, action="append", metavar=("SPEAKER", "ANGLE"),
                        help="Repeat to map speaker labels to angles. Primary is 0.")
    parser.add_argument("--fallback-angle", type=int, help="Camera for gaps and unmapped voices, default 0")
    parser.add_argument("--min-shot", type=float, help="Suppress shots shorter than this many seconds, default 0.6")
    parser.add_argument("--hold-gap", type=float, help="Hold the camera across gaps up to this many seconds, default 0.4")
    parser.add_argument("--nudge", nargs=2, action="append", default=[], metavar=("ANGLE", "SECONDS"),
                        help="Fine tune an angle. Positive reads later in its source.")
    parser.add_argument("--size", default="source")
    parser.add_argument("-o", "--out", type=Path, required=True)
    args = parser.parse_args()
    speaker_options = (args.speaker_angle, args.fallback_angle, args.min_shot, args.hold_gap)
    if not (args.speakers or args.auto_speakers) and any(x is not None for x in speaker_options):
        parser.error("Speaker options require --speakers or --auto-speakers")
    try:
        if args.out.suffix.lower() != ".json":
            raise ValueError("Use a new .json path")
        project = assemble(args)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(project, file, ensure_ascii=False, indent=2)
            file.write("\n")
        result = {"project": str(args.out), "cameraSync": project["cameraSync"]}
        if "speakerSwitch" in project:
            result["speakerSwitch"] = project["speakerSwitch"]
        print(json.dumps(result))
    except (ValueError, OSError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
