"""Insert silent local cutaways matched to timed speech in a copy of a v2 project."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import scenes
import semantic
from captions import read_srt
from karaoke import on_timeline, phrases, read_words
from project import frames, integer, number, portable, validate
from tracks import bus


STOP = set("""
a an and are as at be but by do for from have he her here his i in is it its me my of on
or our she so that the their there they this to was we were what when will with you your
а без бы в во вот вы да для до его ее за и из или их как к мы на не но о он она они от
по с со так то ты у что это я
""".split())


def speech_groups(path, project, source, total):
    fps = project["fps"]
    srt = path.suffix.lower() == ".srt"
    if srt:
        rows = [dict(start=a/1000, end=b/1000, text=text)
                for a, b, text in read_srt(path, fps=1000)]
    else:
        rows = json.loads(path.read_bytes())
    words = on_timeline(read_words(rows), bus(project)["clips"], source)
    if any(w["end"] > (total+1)/fps for w in words):
        raise ValueError("Transcript exceeds the timeline. Check --source and the selected audio.")
    for w in words:
        w["start"] = frames(w["start"], fps)
        w["end"] = frames(w["end"], fps)
    return [(g[0]["start"], " ".join(w["text"] for w in g))
            for g in phrases(words, fps, total, 1 if srt else 7)]


def encode_queries(texts):
    """Load CLIP once, including when its runtime lives in the speech environment."""
    semantic.models()
    try:
        encode = semantic.text_encoder()
    except ImportError:
        python = semantic.DATA/"speech/bin/python"
        if not python.is_file():
            raise
        # The speech environment may lack Pillow, which the project interpreter uses.
        # Send only JSON over stdin and import the trusted encoder by its script path.
        worker = """
import json, sys
sys.path.insert(0, sys.argv[1])
import semantic
encode = semantic.text_encoder()
json.dump([semantic.pack(encode(s)) for s in json.load(sys.stdin)], sys.stdout)
"""
        result = subprocess.run([str(python), "-I", "-B", "-c", worker,
                                 str(Path(__file__).resolve().parent)],
                                input=json.dumps(texts), capture_output=True, text=True)
        if result.returncode:
            raise ValueError("Could not run local CLIP. Check the semantic.py environment.")
        return dict(zip(texts, json.loads(result.stdout)))
    return {text: encode(text) for text in texts}


def ranker(folder, data, groups, mode, clip_min, report):
    index = folder/"clip.json"
    if mode == "clip" or (mode == "auto" and index.is_file()):
        if not index.is_file():
            raise ValueError("Build a semantic.py index for --mode clip")
        embeddings = json.loads(index.read_bytes())
        try:
            queries = encode_queries(list(dict.fromkeys(text for _, text in groups)))
        except (ImportError, OSError, ValueError) as err:
            if mode == "clip":
                raise
            report["warning"] = f"Falling back to keywords. {err}"
        else:
            report["mode"] = "clip"

            def rank(text):
                return [s for s in semantic.rank(data, embeddings, text, queries.__getitem__)
                        if s["score"] >= clip_min]
            return rank

    report["mode"] = "keywords"

    def keywords(text):
        query = " ".join(w for w in scenes.words(text) if w not in STOP)
        return scenes.rank(data["scenes"], query, match_any=True) if query else []
    return keywords


def plan(project, groups, rank, track, seconds, gap, limit, report):
    clips, fps = project["clips"], project["fps"]
    settings = project.get("trackSettings", {}).get(str(track), {})
    if settings.get("hidden") or (settings.get("solo") and not any(c["track"] == track for c in clips)):
        raise ValueError("Choose a visible track without an inactive solo setting")
    ids = {c["id"] for c in clips}
    used, blocked, inserts = {}, [], []
    total = max(round((c["at"]+c["duration"])*fps) for c in clips)
    for c in clips:
        if c["kind"] == "video":
            used.setdefault(c["path"], []).append((c["offset"], c["offset"]+c["duration"]*c["speed"]))
        overlay = c["kind"] == "text" or c.get("karaoke")
        if (c["kind"] == "video" and c["track"] >= track) or (overlay and c["track"] < track):
            blocked.append((round(c["at"]*fps), round((c["at"]+c["duration"])*fps)))

    available, serial = 0, 0
    for start, text in groups:
        record = dict(at=start/fps, text=text)
        report["cues"].append(record)
        if len(inserts) >= limit or start < available:
            record["skip"] = "limit" if len(inserts) >= limit else "spacing"
            continue
        room = min(total-start, math.floor(seconds*fps+1e-9))
        for a, b in blocked:
            if b > start:
                room = min(room, a-start)
        minimum = math.floor(.4*fps)
        if room < minimum:
            record["skip"] = "no room"
            continue
        hits = rank(text)
        for hit in hits:
            path, a, b = hit["path"], hit["start"], hit["end"]
            if any(a < end and b > begin for begin, end in used.get(path, [])):
                continue
            count = min(room, math.floor((b-a)*fps+1e-9))
            if count < minimum:
                continue
            # Keep the indexed sample inside the edit, even for long intervals.
            duration = count/fps
            offset = max(a, min(b-duration, hit.get("at", (a+b)/2)-duration/2))
            while f"broll-{serial}" in ids:
                serial += 1
            name = f"broll-{serial}"
            ids.add(name)
            inserts.append(dict(id=name, kind="video", path=path, track=track, at=start/fps,
                                duration=duration, offset=offset, fit="cover", volume=0))
            used.setdefault(path, []).append((a, b))
            available = start+count+math.ceil(gap*fps)
            record.update(clip=name, scene=hit["id"], score=hit["score"], duration=duration,
                          offset=offset, evidence=hit.get("evidence", hit.get("matched")))
            break
        else:
            record["skip"] = "used or too short" if hits else "no match"
    return inserts


def build(project, transcript, library, out, source=None, mode="auto", track=1,
          seconds=2, gap=2, limit=8, clip_min=.24):
    integer(track, 1, 31, "track")
    integer(limit, 1, 10000, "limit")
    number(gap, 0, 86400, "gap")
    number(seconds, .4, 86400, "seconds")
    number(clip_min, 0, 2, "clip-min")
    out = out.expanduser()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a fresh output directory")
    out = out.resolve()
    project = project.expanduser().resolve(strict=True)
    raw = json.loads(project.read_bytes())
    checked = validate(raw, project.parent)
    for original, normalized in zip(raw["clips"], checked["clips"]):
        if original.get("karaoke"):
            normalized["karaoke"] = True
        if normalized.get("path"):
            original["path"] = normalized["path"]
    total = max(round((c["at"]+c["duration"])*checked["fps"]) for c in checked["clips"])
    groups = speech_groups(transcript.expanduser(), checked, source, total)
    folder = library.expanduser().resolve(strict=True)
    if folder.is_file() and folder.name == "index.json":
        folder = folder.parent
    data = semantic.read(folder)
    for scene in data["scenes"]:
        scene["path"] = str((folder/scene["path"]).resolve())
        a = number(scene["start"], 0, 86400, "scene start")
        number(scene["end"], a, 86400, "scene end")
        if "at" in scene:
            number(scene["at"], a, scene["end"], "scene sample")
        for key, default in (("labels", []), ("speech", ""), ("ocr", "")):
            scene.setdefault(key, default)
        if scene.get("description") and scene["description"] not in scene["labels"]:
            scene["labels"].append(scene["description"])
    report = dict(cues=[])
    rank = ranker(folder, data, groups, mode, clip_min, report)
    inserts = plan(checked, groups, rank, track, seconds, gap, limit, report)
    # Earlier entries on the same track sit behind existing titles and overlays.
    raw["clips"] = inserts + raw["clips"]
    validate(raw, project.parent)
    report["inserted"] = len(inserts)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        target = Path(tmp)/"edit"
        target.mkdir()
        for filename, obj in (("project.json", portable(raw, out)), ("matches.json", report)):
            (target/filename).write_text(json.dumps(obj, ensure_ascii=False, indent=2,
                                                   allow_nan=False)+"\n", encoding="utf-8")
        target.rename(out)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("transcript", type=Path, help="Timed words JSON or SRT")
    parser.add_argument("library", type=Path, help="scenes.py or semantic.py index directory")
    parser.add_argument("--out", "-o", type=Path, required=True)
    parser.add_argument("--source", type=Path, help="Map original timestamps through cuts and speeds")
    parser.add_argument("--mode", choices=("auto", "clip", "keywords"), default="auto")
    parser.add_argument("--clip-min", type=float, default=.24, help="Minimum semantic score")
    parser.add_argument("--track", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=2, help="Maximum insert length")
    parser.add_argument("--gap", type=float, default=2, help="Minimum seconds between inserts")
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args()
    try:
        report = build(**vars(args))
        if "warning" in report:
            print(report["warning"], file=sys.stderr)
        print(f"{report['inserted']} inserts using {report['mode']} in {args.out/'project.json'}")
    except (OSError, ValueError, ImportError, TypeError, KeyError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
