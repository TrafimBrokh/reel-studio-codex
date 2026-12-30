"""Make a local, editable rough cut from a brief and footage, then render and review it."""
import argparse
import contextlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import broll
import director
import highlights
import reel
import scenes
import takes
import talking_head_cut
import talking_head_plan
from captions import FPS, write_srt
from project import media_info, portable, validate


# Extract content requests before parsing layout. A quoted topic may itself
# contain a runtime, an effect or a word such as "mute".
REQUEST = re.compile(
    r'\b(?:(?P<topic>topic|about|тема|про)|(?P<exclude>exclude|skip|исключи|вырежи)|'
    r'(?P<ending>(?:end|finish|close) (?:with|on)|(?:закончи|заверши)(?: кадром)?))'
    r'\s*[:=]?\s*(?:"([^"]+)"|«([^»]+)»|“([^”]+)”|\'([^\']+)\')', re.I)


def requests(brief, topic="", end_with="", exclude=()):
    if not brief.strip() or len(brief) > 2000 or "\0" in brief:
        raise ValueError("Supply a brief of 1 to 2000 characters")
    fields = dict(topic=topic, ending=end_with, exclude=list(exclude))

    def extract(match):
        key = next(k for k in fields if match[k])
        value = next(v for v in match.groups()[3:] if v).strip()
        if key == "exclude":
            fields[key].append(value)
        elif fields[key] and fields[key] != value:
            raise ValueError(f"Supply just one {key}")
        else:
            fields[key] = value
        return " "

    layout = REQUEST.sub(extract, brief)
    # A closing action may also be the last unquoted clause.
    tail = re.search(r"\b(?:(?:end|finish|close) (?:with|on)|(?:закончи|заверши)(?: кадром)?)"
                     r"\s+([\w -]+)[.!]?\s*$", layout, re.I)
    if tail:
        if fields["ending"] and fields["ending"] != tail[1].strip():
            raise ValueError("Supply just one ending")
        fields["ending"] = tail[1].strip()
        layout = layout[:tail.start()]
    layout = layout.strip() or "montage"
    for value in [fields["topic"], fields["ending"], *fields["exclude"]]:
        if value and not scenes.words(value):
            raise ValueError("Use words for topic, ending and excluded phrases")
    return layout, fields


def quality_options(parser):
    parser.add_argument("--delivery", choices=takes.DELIVERIES,
                        default="off", help="Compare vocal delivery within repeated spoken takes")
    parser.add_argument("--adaptive-opening", action="store_true",
                        help="Adapt the first five seconds to observed footage and timed speech")


def talking_head_options(parser):
    quality_options(parser)
    group = parser.add_argument_group("Word-timed dialogue")
    group.add_argument("--talking-head", action="store_true",
                       help="Tighten only measured quiet and cue inserts on real words")
    group.add_argument("--words", action="append", default=[], type=Path,
                       help="Source word JSON or WhisperX in primary order, - for local transcription")
    group.add_argument("--rapid-opening", action="store_true",
                       help="Allow shorter cutaways from 3 to 7 seconds")
    group.add_argument("--intimate", action="store_true", help="Limit cutaway occupancy to 25 percent")
    group.add_argument("--trim-fillers", action="store_true", help="Remove isolated timed hesitations")


def transcripts(files, supplied, language, disabled, work, report, *, timing=None, words=()):
    if len(supplied) > len(files) or (disabled and (supplied or language)):
        raise ValueError("Match --srt to each primary recording in order, or use --no-speech alone")
    result = {}
    for i, path in enumerate(files):
        meta = media_info(path)
        source = supplied[i] if i < len(supplied) else None
        record = dict(input=i+1, file=path.name)
        report["sources"].append(record)
        word_path = words[i] if i < len(words) and str(words[i]) != "-" else None
        if word_path and (meta["kind"] != "video" or not meta["audio"]):
            raise ValueError("--words requires a video with sound")
        if source and str(source) != "-":
            if timing is not None and not word_path:
                raise ValueError("Supply matching --words with each --srt in --talking-head mode")
            if meta["kind"] != "video" or not meta["audio"]:
                raise ValueError("A source SRT needs a video with sound")
            result[path] = reel.local(source)
            record["speech"] = "supplied"
        elif word_path:
            result[path] = work/f"speech-{i}.srt"
            record["speech"] = "words"
        elif not disabled and meta["kind"] == "video" and meta["audio"]:
            dst = work/f"speech-{i}.srt"
            if timing is not None:
                word_path = work/f"speech-{i}.json"
            if scenes.transcript(path, dst, language, word_path):
                result[path] = dst
                record["speech"] = "local"
            else:
                record["speech"] = "none detected"
        else:
            record["speech"] = "disabled" if disabled else "no audio"
        if timing is not None and path in result:
            timing[path] = talking_head_cut.source_words(
                word_path, result[path], meta["duration"], generate=record["speech"] == "words")
    return result


def passages(sources, fps, fields, out, report, timing=None, delivery="off", bridges=None):
    """Keep original cue times and a disjoint source clock for global ranking."""
    cues, records, base = [], {}, 0
    for source, srt in sources.items():
        settings = argparse.Namespace(video=source, srt=srt, out=out/"project.json",
                                      alternate=[], captions=True, gap=.55, pad=.1,
                                      cue_lines=False, threshold=.82, window=25,
                                      size="source", visual="frames", delivery=delivery)
        data = takes.assemble(settings)
        groups = {}
        for clip in data["clips"]:
            if clip["kind"] == "video":
                # takes.assemble emits each take followed by its source cues.
                current = []
                groups[clip["id"]] = clip, current
            else:
                current.append(clip)
        pending = None
        for group in data["takeReview"]:
            choices = group["candidates"]
            chosen = next(c for c in choices if c["selected"])
            if len(choices) > 1:
                report["retakes"].append(choices)
                if delivery != "off":
                    report["delivery"]["decisions"].append(dict(
                        file=os.path.relpath(source, out), group=group["id"],
                        retakeIndex=len(report["retakes"])-1, **group["delivery"]))
            # A context pair spans the entire source interval. A break on
            # either side of a rejected take keeps it out of that interval.
            if choices[0] is not chosen:
                base += 2*fps
            clip, items = groups[group["id"]]
            shift = clip["offset"] - clip["at"]
            subtitles = [(round((c["at"]+shift)*fps), round((c["at"]+shift+c["duration"])*fps),
                          c["text"]) for c in items]
            if any(a >= b for a, b, _ in subtitles):
                raise ValueError("Source subtitle shorter than one output frame")
            if timing is not None:
                subtitles = [(*cue, timing[source][round((item["at"]+shift)*FPS), item["text"]])
                             for cue, item in zip(subtitles, items)]
            start, end = subtitles[0][0], subtitles[-1][1]
            cues.append((base+start, base+end, chosen["text"]))
            # Preserve a selected question when another take lies between it
            # and the reply. Never span the rejected material in a single cut.
            if bridges is not None:
                if pending and chosen is choices[0] and 0 <= start/fps - pending[1] <= 1.5:
                    bridges[base+start] = pending[0]
                pending = None
                if chosen is not choices[-1] and highlights.QUESTION.search(chosen["text"]):
                    pending = base+start, choices[-1]["end"]
            records[base+start] = (source, subtitles, round(chosen["start"]*fps),
                                   round(chosen["end"]*fps))
            if choices[-1] is not chosen:
                base += 2*fps
        # Never pair a question with the first line of a different recording.
        base += round(media_info(source)["duration"]*fps) + 2*fps
    lines = list(highlights.sentences(cues, base, fps, fields["exclude"], True))
    report.update(sentences=len(lines), excluded=sum(not line.allowed for line in lines))
    return lines, records


def dialogue(sources, edit, fields, out, report, *, timing=None, words=None, trim_fillers=False,
             delivery="off"):
    fps = edit.get("fps", 30)
    width, height = director.SIZES[edit.get("aspect", "9:16")]
    target = edit.get("seconds", 60)
    budget = math.floor(target*fps+1e-8)
    if delivery != "off":
        report["delivery"] = dict(target=delivery, decisions=[])
    bridges = {} if delivery != "off" else None
    lines, records = passages(sources, fps, fields, out, report, timing, delivery, bridges)
    if delivery != "off" and not report["delivery"]["decisions"]:
        report["warnings"].append("No comparable repeated takes within any one recording")
    picks = highlights.choose(lines, budget, fps, fields["topic"])
    slack = budget - sum(p.frames for p in picks)
    if bridges:
        questions = {line.cues[0][0]: line for line in lines if line.allowed}
        linked = []
        for pick in picks:
            question = questions.get(bridges.get(pick.start))
            if question and not highlights.QUESTION.search(pick.lines[0].text):
                start, end, _ = question.cues[0]
                if (end-start <= slack and highlights.similarity(question, pick.lines[0]) < .8
                        and not any(p.start <= start < p.end for p in picks)):
                    linked.append(highlights.Candidate((question,), start, end, 0., [], False))
                    slack -= end-start
            linked.append(pick)
        picks = linked
    for name in ("shotSeconds", "speed", "loop", "tail", "audio", "audioVolume", "captions"):
        if edit.get(name):
            report["warnings"].append(f"Ignored {name} in speech mode")
    clips, captions, selected, cursor = [], [], [], 0
    for i, pick in enumerate(picks):
        source, first, left, _ = records[pick.start]
        _, last, _, right = records[pick.lines[-1].cues[0][0]]
        # Preserve internal pauses in selected passages. Add edge handles only
        # from unspoken margins, without sacrificing a sentence to fit the target.
        before = min(slack, first[0][0] - left)
        after = min(slack-before, right - last[-1][1])
        slack -= before + after
        start = first[0][0] - before
        length = pick.frames + before + after
        key = f"passage-{i+1}"
        clip = dict(id=key, track=0, kind="video", path=str(source), offset=start/fps,
                    at=cursor/fps, duration=length/fps, volume=edit.get("sourceVolume", 1),
                    fit=edit.get("fit", "cover"), effect=edit.get("effect", "none"))
        if edit.get("zoom"):
            clip["keyframes"] = [dict(t=length/fps, scale=1.1)]
        clips.append(clip)
        report["cuts"].append(dict(id=key, file=os.path.relpath(source, out), at=cursor/fps,
                                   offset=start/fps, duration=length/fps, matches=pick.matches,
                                   text=" ".join(line.text for line in pick.lines)))
        group = [cue for line in pick.lines for cue in records[line.cues[0][0]][1]]
        if timing is not None:
            selected.append(group)
        else:
            captions.extend((cursor+a-start, cursor+b-start, text) for a, b, text in group)
        cursor += length
    if timing is not None:
        clips, captions, mapped, cursor = talking_head_cut.tighten(
            clips, selected, report, fps, trim_fillers)
        words.extend(mapped)
    director.apply_fades(clips, edit)
    span = min(round(2.5*fps), cursor//(2 if "title" in edit and "cta" in edit else 1))
    for key in ("title", "cta"):
        if key in edit:
            clips.append(dict(id=key, track=2, kind="text", text=edit[key], y=.26,
                              at=0 if key == "title" else (cursor-span)/fps,
                              duration=span/fps, fontSize=round(min(width, height)*.075)))
    if edit.get("subtitles", True):
        for i, (start, end, text) in enumerate(captions):
            clips.append(dict(id=f"caption-{i}", kind="text", track=3, text=text, caption=True,
                              at=start/fps, duration=(end-start)/fps, y=.73,
                              fontSize=round(min(width, height)*.055)))
    report.update(mode="speech", targetSeconds=target)
    project = dict(version=2, name="Dialogue cut", width=width, height=height, fps=fps, clips=clips)
    return project, [(a, text) for a, _, text in captions]


def visual_index(files, work, basic, report):
    if not files:
        return []
    folder = work/"shots"
    cmd = [sys.executable, "-B", str(Path(__file__).with_name("scenes.py")), "index",
           *map(str, files), "--out", str(folder)]
    if basic or sys.platform != "darwin" or not shutil.which("swift"):
        cmd.append("--no-vision")
    if basic:
        cmd.extend(["--describe", "basic"])
    reel.run(cmd)
    data = json.loads((folder/"index.json").read_bytes())
    report["warnings"].extend(data.get("warnings", []))
    for shot in data["scenes"]:
        shot["path"] = str((folder/shot["path"]).resolve())
    return data["scenes"]


def visual_hits(shots, query, partial=False):
    terms = [w for w in scenes.words(query) if w not in broll.STOP]
    if not terms:
        return []
    text = " ".join(terms)
    hits = scenes.rank(shots, text, field="visual", match_any=partial)
    if hits:
        return hits
    # Keep filename evidence separate so it cannot pass as a detected action.
    named = [dict(s, labels=[Path(s["path"]).stem], actions=[], description="") for s in shots]
    return [dict(hit, matched=["filename"]) for hit in
            scenes.rank(named, text, field="visual", match_any=partial)]


def selected_moments(library, clips):
    """Reuse only manually marked intervals for annotated channel clips."""
    from footage_search import video_record, reviewed
    from footage_records import verified_file, read_metadata
    chosen, marked = [], set()
    for clip in clips:
        path, row = video_record(library, clip.stem)
        if verified_file(path, row) != clip:
            raise ValueError("Selected footage must belong to this library")
        sidecar = path.with_name(row["id"] + ".review.json")
        if not os.path.lexists(sidecar):
            continue
        note = read_metadata(sidecar)
        checked = reviewed(row, note)
        marked.add(clip)
        for i, moment in enumerate(note["moments"], 1):
            start, end = moment["start"], moment["end"]
            label = moment["label"]
            labels = list(dict.fromkeys([label, *[t for t in scenes.words(label) if len(t) >= 4]]))
            if len(note["moments"]) == 1:
                labels.extend(checked["tags"])
            chosen.append(dict(id=f"{row['id']}-m{i}", path=str(clip), start=start, end=end,
                               at=(start + end)/2, labels=labels, actions=[], description=label,
                               speech="", ocr=""))
    return chosen, marked


def illustrate(project, groups, files, extra, ending, work, basic, report, *,
               words=None, rapid=False, intimate=False, library=None, adaptive=False):
    fps = project["fps"]
    total = max(round((c["at"]+c["duration"])*fps) for c in project["clips"])
    report["seconds"] = total/fps
    pool = list(extra)
    if ending:
        pool.extend(p for p in files if media_info(p)["kind"] == "video")
    shots = []
    if library is not None and extra:
        shots, marked = selected_moments(library, extra)
        pool = [p for p in pool if p not in marked]
        report["reviewedMoments"] = [
            {k: item[k] for k in ("id", "start", "end", "description")} for item in shots]
    if pool and (ending or groups):
        shots.extend(visual_index(pool, work, basic, report))
    if ending:
        result = report["ending"] = dict(query=ending, status="unmatched")
        for hit in visual_hits(shots, ending):
            count = min(2*fps, max(1, total//2), math.floor((hit["end"]-hit["start"])*fps+1e-9))
            if count < .4*fps:
                continue
            offset = max(hit["start"], min(hit["end"]-count/fps, hit["at"]-count/(2*fps)))
            project["clips"].append(dict(id="ending", kind="video", path=hit["path"], track=1,
                                         offset=offset, duration=count/fps, at=(total-count)/fps,
                                         fit="cover", volume=0))
            result.update(status="candidate", evidence=hit["matched"], scene=hit["id"],
                          file=Path(hit["path"]).name, at=(total-count)/fps, offset=offset,
                          duration=count/fps, description=hit.get("description", ""))
            break
        if result["status"] == "unmatched":
            report["warnings"].append("No matching closing shot. Check the original ending.")
    if words is not None:
        matches = report["broll"] = {}
        eligible = [s for s in shots if Path(s["path"]) in extra]
        additions = talking_head_plan.plan(validate(project, work), words, eligible, matches,
                                           rapid=rapid, intimate=intimate,
                                           **(dict(adaptive=True, faces=not basic) if adaptive else {}))
        project["clips"].extend(additions)
        if adaptive:
            talking_head_plan.apply_opening(project, matches)
        if matches["coverage"]["longGaps"]:
            report["warnings"].append("Check long stretches without cutaways in review.json")
    elif groups and extra:
        eligible = [s for s in shots if Path(s["path"]) in extra]
        matches = report["broll"] = dict(cues=[])
        additions = broll.plan(validate(project, work), groups,
                               lambda text: visual_hits(eligible, text, True), 1, 2, 2, 8, matches)
        matches["inserted"] = len(additions)
        project["clips"].extend(additions)


def save(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def build(args, *, reserve_graphics=False):
    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("Choose a fresh output directory")
    strict = getattr(args, "talking_head", False)
    adaptive = getattr(args, "adaptive_opening", False)
    delivery = getattr(args, "delivery", "off")
    if adaptive and not strict:
        raise ValueError("--adaptive-opening requires --talking-head")
    if delivery != "off" and args.no_speech:
        raise ValueError("Delivery comparison requires spoken takes")
    rapid, intimate = getattr(args, "rapid_opening", False), getattr(args, "intimate", False)
    trim_fillers = getattr(args, "trim_fillers", False)
    supplied = getattr(args, "words", []) or []
    if not strict and (rapid or intimate or trim_fillers or supplied):
        raise ValueError("--words, --intimate, --rapid-opening and --trim-fillers require --talking-head")
    if strict and (args.no_speech or len(supplied) > len(args.media)):
        raise ValueError("--talking-head requires speech and at most one --words per primary")
    timing = {} if strict else None
    words = [] if strict else None
    files = [reel.local(path) for path in args.media]
    extra = [reel.local(path) for path in args.broll]
    unique = {talking_head_plan.identity(p) for p in files+extra}
    if len(files) > 16 or len(extra) > 16 or len(unique) != len(files)+len(extra):
        raise ValueError("Use up to 16 distinct primary files and 16 distinct cutaways")
    if (any(media_info(p)["kind"] == "audio" for p in files)
            or any(media_info(p)["kind"] != "video" for p in extra)):
        raise ValueError("Use primary videos or stills and video cutaways")
    layout, fields = requests(args.brief, args.topic, args.end_with, args.exclude)
    if strict and fields["ending"]:
        raise ValueError("Remove --end-with or the closing shot request to protect the speaker ending")
    edit = director.parse(layout, len(files))
    director.check(edit, len(files))
    channel = getattr(args, "channel", None)
    memory_library = getattr(args, "memory_library", None)
    report = dict(sources=[], retakes=[], cuts=[], warnings=[], requests=fields)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        sources = transcripts(files, args.srt, args.language, args.no_speech, work, report,
                              timing=timing, words=supplied)
        ordered = [files[i-1] for i in edit["order"]] if "order" in edit else files
        spoken = {p: sources[p] for p in ordered if p in sources}
        if spoken:
            edit = director.channel_edit(edit, channel, memory_library)
            if strict and not edit.get("sourceVolume", 1):
                raise ValueError("--talking-head requires audible speech")
            project, groups = dialogue(spoken, edit, fields, out, report, timing=timing,
                                       words=words, trim_fillers=trim_fillers, delivery=delivery)
            if reserve_graphics:
                # Reserve lane 3 below captions on new Producer assemblies only.
                for clip in project["clips"]:
                    if clip.get("caption"):
                        clip["track"] = 4
            extra.extend(p for p in ordered if p not in spoken and media_info(p)["kind"] == "video")
            if any(media_info(p)["kind"] == "image" for p in ordered):
                report["warnings"].append("Stills skipped in dialogue mode")
        else:
            if strict:
                raise ValueError("--talking-head requires at least one source with timed speech")
            if delivery != "off":
                raise ValueError("Delivery comparison requires a transcript and spoken takes")
            if fields["topic"] or fields["exclude"]:
                raise ValueError("Supply a transcript for speech selection or remove the speech filters")
            project, groups = director.plan(layout, files, model="", channel=channel,
                                            memory_library=memory_library), []
            report["mode"] = "director"
            if extra and not fields["ending"]:
                report["warnings"].append("No spoken cues to match cutaways")
        illustrate(project, groups, ordered, extra, fields["ending"], work, args.basic, report,
                   words=words, rapid=rapid, intimate=intimate, adaptive=adaptive,
                   library=getattr(args, "cutaway_library", None))
    if len(project["clips"]) > 512:
        raise ValueError("Shorten the edit to at most 512 clips including captions")
    if args.size:
        width, height = reel.dimensions(project, args.size)
        ratio = min(width/project["width"], height/project["height"])
        for clip in project["clips"]:
            if clip["kind"] == "text":
                clip["fontSize"] = max(1, round(clip["fontSize"]*ratio))
        project.update(width=width, height=height)
    validate(project, out)
    out.mkdir(parents=True, mode=0o700)
    path = out/"project.json"
    save(path, portable(project, out))
    fps = project["fps"]
    cues = [(round(c["at"]*fps), round((c["at"]+c["duration"])*fps), c["text"])
            for c in project["clips"] if c.get("caption")]
    if cues:
        write_srt(cues, out/"captions.srt", fps)
    if strict:
        save(out/"words.json", words)
    save(out/"review.json", report)
    output = None
    if not args.no_render:
        import timeline
        output = timeline.render(project, out, out/"export")
        with contextlib.redirect_stdout(sys.stderr):
            reel.review(argparse.Namespace(video=output, plan=path, out=out/"check"))
    from brief_report import build_report
    audit = build_report(args.brief, path, output, media=files, format="mp4" if output else None,
                         size=[project["width"], project["height"]] if args.size else None)
    save(out/"brief.json", audit)
    return dict(project=str(path), review=str(out/"review.json"), seconds=report["seconds"],
                mode=report["mode"], audit=audit["status"], export=str(output) if output else None,
                warnings=report["warnings"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path, nargs="+")
    parser.add_argument("--brief", required=True, help="Local English or Russian edit brief")
    director.channel_options(parser)
    talking_head_options(parser)
    parser.add_argument("--srt", action="append", default=[], type=Path,
                        help="Source SRT per primary in order. Use - to transcribe")
    parser.add_argument("--language", help="Spoken language code for local transcription")
    parser.add_argument("--no-speech", action="store_true", help="Plan a visual montage only")
    parser.add_argument("--topic", default="", help="Keep passages mentioning this topic")
    parser.add_argument("--exclude", action="append", default=[], help="Skip a phrase, repeatable")
    parser.add_argument("--broll", action="append", default=[], type=Path, help="Cutaway video, repeatable")
    parser.add_argument("--end-with", default="", help="Visual query for a closing shot")
    parser.add_argument("--basic", action="store_true", help="Skip Vision and CLIP for shot analysis")
    parser.add_argument("--no-render", action="store_true", help="Save the editable draft and review only")
    parser.add_argument("--size", help="Canvas and export size, e.g. 720x1280")
    parser.add_argument("-o", "--out", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, ImportError, KeyError, TypeError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
