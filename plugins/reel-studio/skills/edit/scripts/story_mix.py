"""Add editable gain automation for a licensed local bed on a fresh timeline."""
import argparse
import os
from pathlib import Path

from karaoke import read_words, save
from mix import HZ, mix
from project import media_info, number, validate
from reel import local
from short_project import free_track, project_copy, read_json
from story_envelope import build_envelope, keyframes
from tracks import bus


def _dialogue(words, duration):
    """Allow a zero-length ASR token, ducking at least one audio sample."""
    spans = []
    for word in read_words(words):
        start, end = word["start"], word["end"]
        if start > duration + 1e-6 or end > duration + 1e-6:
            raise ValueError("Use words timed to this edit, after cuts")
        start = min(start, duration - 1/HZ)
        spans.append((start, min(duration, max(end, start + 1/HZ))))
    return spans


def build(project, bed, climax, out, *, offset=0, words=None, bed_db=-18, accent_db=4,
          duck_db=8, preview=False):
    """Add a distinct timeline audio clip. Never modify the supplied recording."""
    with project_copy(project, out) as (raw, data, stage):
        clips = data["clips"]
        fps = data["fps"]
        duration = round(max(c["at"] + c["duration"] for c in clips) * fps) / fps
        if any(c["id"] == "story-bed" for c in clips):
            raise ValueError("A story-bed already exists. Start from the original edit")
        if any(row.get("solo") for row in data.get("trackSettings", {}).values()):
            raise ValueError("Resolve solo tracks before adding a bed")
        track = free_track(data)
        recording = local(bed)
        info = media_info(recording)
        if info["kind"] != "audio":
            raise ValueError("Supply an authorized local audio file")
        if any(c["kind"] == "audio" and recording.samefile(c["path"]) for c in clips):
            raise ValueError("This recording is already on the timeline")
        number(offset, 0, 86400, "offset")
        if offset + duration > info["duration"] + 1/HZ:
            raise ValueError("The recording is too short for this offset and edit")
        dialogue = [] if words is None else _dialogue(words, duration)
        points = build_envelope(duration, climax, dialogue,
                                bed_db=bed_db, accent_db=accent_db, duck_db=duck_db)
        raw["clips"].append(dict(id="story-bed", kind="audio", track=track, at=0,
                                 path=os.path.relpath(recording, stage), offset=offset,
                                 duration=duration, volume=0, keyframes=keyframes(points)))
        finished = validate(raw, stage)
        if preview and not mix(bus(finished), stage / "preview.wav"):
            raise ValueError("No audible preview was produced")
        save(stage / "story-mix.json", dict(duration=duration, climax=climax, track=track,
                                           offset=offset, bedDb=bed_db, accentDb=accent_db,
                                           duckDb=duck_db, dialogue=dialogue, points=points))
    return Path(out).expanduser().resolve() / "project.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", "-o", type=Path, required=True, help="New directory")
    parser.add_argument("--bed", type=Path, required=True, help="Authorized local audio file")
    parser.add_argument("--climax", type=float, required=True, help="Peak in timeline seconds")
    parser.add_argument("--offset", type=float, default=0, help="Start inside the recording in seconds")
    parser.add_argument("--words", type=Path, help="Timed word JSON on the final timeline for ducking")
    parser.add_argument("--bed-db", type=float, default=-18, help="Bed gain in dB")
    parser.add_argument("--accent-db", type=float, default=4, help="Lift at climax in dB")
    parser.add_argument("--duck-db", type=float, default=8, help="Reduction during speech in dB")
    parser.add_argument("--preview", action="store_true", help="Render the mix to preview.wav")
    args = parser.parse_args()
    try:
        if args.words:
            args.words = read_json(args.words)
            if args.words is None:
                raise ValueError("Expected an array of timed words")
        print(build(**vars(args)))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
