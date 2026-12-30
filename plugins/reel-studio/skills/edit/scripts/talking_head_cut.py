"""Synchronize real word timestamps with selected dialogue and measured pauses."""
from argparse import Namespace
import json
import math
from pathlib import Path

from captions import FPS, read_srt, remap
from reel import local
import takes
from talking_head_words import read_timed_words
from transcribe import render_srt


def source_words(path, srt, duration, *, generate=False):
    """Match words to specific SRT cues before any frame rounding or selection."""
    words = read_timed_words(json.loads(local(path).read_bytes()))
    if any(w["end"] > duration+.001 for w in words):
        raise ValueError("Word timestamps exceed the source recording")
    if generate:
        # A supplied words file alone is enough for an offline edit. Use the
        # recognizer's normal phrase boundaries, without loading its model.
        segment = Namespace(words=[Namespace(start=w["start"], end=w["end"], word=w["text"])
                                   for w in words])
        with srt.open("x", encoding="utf-8") as file:
            file.write(render_srt([segment], duration))
    result, i = {}, 0
    for (tick, _, text), (a, b, _) in zip(read_srt(srt, FPS), read_srt(srt, fps=1000)):
        group, tokens = [], []
        expected = takes.words(text)
        while i < len(words) and (len(tokens) < len(expected) or not group):
            word = words[i]
            if word["start"] < a/1000-.04 or word["end"] > b/1000+.04:
                raise ValueError(f"Check --words timing against the source SRT at {a/1000:.3f}s")
            tokens.extend(takes.words(word["text"]))
            group.append(word)
            i += 1
        if not group or tokens != expected:
            raise ValueError(f"Check --words text against the source SRT at {a/1000:.3f}s")
        result[tick, text] = group
    if i != len(words):
        raise ValueError("Extra words beyond the source SRT")
    return result


def filler_cuts(words, fps):
    """Only isolated, short hesitations between two protected non-filler words."""
    protected_end = 0
    for i in range(1, len(words)-1):
        previous, item, following = words[i-1:i+2]
        protected_end = max(protected_end, previous["end"])
        if item["text"].casefold().strip(",.…") not in takes.FILLERS:
            continue
        if any(f in takes.FILLERS for w in (previous, following) for f in takes.words(w["text"])):
            continue
        if not .08 <= item["end"]-item["start"] <= .65:
            continue
        if item["start"]-protected_end < .2 or following["start"]-item["end"] < .2:
            continue
        if previous.get("speaker") != item.get("speaker") or following.get("speaker") != item.get("speaker"):
            continue
        yield i, math.floor((item["start"]-.04)*fps), math.ceil((item["end"]+.04)*fps)


def tighten(clips, selected, report, fps, trim_fillers):
    """Apply one keep list to video, captions and the timeline word sidecar."""
    edited, captions, mapped, cursor = [], [], [], 0
    removed = report["trims"] = []
    levels, details = {}, []
    for clip, groups, detail in zip(clips, selected, report["cuts"]):
        source = Path(clip["path"])
        first = round(clip["offset"]*fps)
        last = first + round(clip["duration"]*fps)
        words = [w for _, _, _, group in groups for w in group]
        if source not in levels:
            levels[source] = takes.measure(source)
        cuts = takes.silence_cuts(source, first/fps, last/fps, words, fps, levels=levels[source])
        fillers = list(filler_cuts(words, fps)) if trim_fillers else []
        discard = {id(words[i]) for i, _, _ in fillers}
        intervals = [(a, b, "silence") for a, b in cuts]
        intervals += [(a, b, "filler") for _, a, b in fillers]
        spans, left = [], first
        for a, b, reason in sorted(intervals):
            if not left <= a < b < last:
                raise ValueError("Check audio trims against the selected speech")
            if a > left:
                spans.append((left, a))
            removed.append(dict(file=detail["file"], start=a/fps, end=b/fps, reason=reason))
            left = b
        spans.append((left, last))
        cues = []
        for a, b, text, group in groups:
            kept = [w["text"] for w in group if id(w) not in discard]
            if kept:
                cues.append((a, b, text if len(kept) == len(group) else " ".join(kept)))
        captions.extend((cursor+a, cursor+b, text) for a, b, text in remap(cues, spans))
        for j, (a, b) in enumerate(spans):
            key = clip["id"] + (f"-part-{j+1}" if j else "")
            length = (b-a)/fps
            part = dict(clip, id=key, offset=a/fps, duration=length, at=cursor/fps)
            if "keyframes" in part:
                part["keyframes"] = [dict(t=length, scale=1.1)]
            edited.append(part)
            # Word membership comes from retained cue identity, never from a
            # millisecond of overlap with an excluded sentence on a frame edge.
            rows = [w for w in words if id(w) not in discard
                    and (not j or w["start"] >= a/fps)
                    and (j == len(spans)-1 or w["start"] < b/fps)]
            details.append(dict(detail, id=key, at=cursor/fps, offset=a/fps, duration=length,
                                text=" ".join(w["text"] for w in rows)))

            def mapped_time(t):
                return max(cursor/fps, min((cursor+b-a)/fps, t+(cursor-a)/fps))

            for k, word in enumerate(rows):
                row = dict(word, start=mapped_time(word["start"]), end=mapped_time(word["end"]))
                if not k and mapped:
                    row["breakBefore"] = True
                mapped.append(row)
            cursor += b-a
    report["cuts"] = details
    return edited, captions, mapped, cursor
