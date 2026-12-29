"""Generate local macOS narration from plain text or timed SRT and add it to a v2 edit."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import wave

from captions import FPS, read_srt
from project import validate

HZ = 48000
SAY = "/usr/bin/say"


def voices(language=None):
    """Match locales directly from say, including voice names containing spaces."""
    locale = (language or "").replace("-", "_").lower()
    result = subprocess.run([SAY, "-v", "?"], capture_output=True, check=True, encoding="utf-8")
    available = []
    for line in result.stdout.splitlines():
        match = re.match(r"^(.+?)\s+([a-zA-Z]{2,3}(?:[_-]\w+)+)\s+#", line)
        if match:
            name, code = match.groups()
            normalized = code.replace("-", "_").lower()
            if not locale or locale == normalized or normalized.startswith(locale + "_"):
                available.append(dict(name=name.strip(), language=code))
    return available


def choose_voice(language, name):
    choices = voices(language)
    if name:
        choices = [v for v in choices if v["name"].casefold() == name.casefold()]
    if not choices:
        raise ValueError("No matching installed voice. Check voiceover.py list.")
    # Prefer conventional system narration over effect voices e.g. Bells.
    preferred = ("Samantha", "Daniel", "Milena", "Lesya", "Thomas", "Monica", "Anna")
    return next((v for n in preferred for v in choices if v["name"] == n), choices[0])


def cues(path):
    if path.suffix.lower() == ".srt":
        segments = [(a/FPS, b/FPS, text) for a, b, text in read_srt(path)]
    elif path.suffix.lower() == ".txt":
        segments = [(0., None, path.read_text(encoding="utf-8-sig").strip())]
    else:
        raise ValueError("Choose a UTF-8 .txt script or .srt subtitle file")
    previous = 0
    for start, end, text in segments:
        if not text.strip() or "[[" in text or "\0" in text:
            raise ValueError("Use plain narration without empty cues or speech control commands")
        if start < previous or (end and end > 3600):
            raise ValueError("Use ordered, non-overlapping SRT cues within one hour")
        previous = end
    return segments


def synthesize(work, text, voice, rate, target=None):
    """Produce mono signed 16-bit samples. Never truncate a word to fit its cue."""
    script, source = work/"line.txt", work/"line.aiff"
    script.write_text(text, encoding="utf-8")
    source.unlink(missing_ok=True)
    subprocess.run([SAY, "-v", voice, "-r", str(rate), "-o", str(source), "-f", str(script)],
                   check=True, stdin=subprocess.DEVNULL, capture_output=True)

    def decode(speed):
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(source)]
        if speed > 1:
            cmd += ["-af", f"atempo={speed:.6f}"]
        result = subprocess.run(cmd + ["-ar", str(HZ), "-ac", "1", "-f", "s16le", "-"],
                                check=True, capture_output=True)
        if not any(result.stdout):
            raise ValueError("Voice generated no speech. Check the language and installed voice.")
        return result.stdout

    raw = decode(1)
    if target and len(raw) > 2*target:
        # atempo uses overlapping windows. Allow for a short tail at the end.
        factor = len(raw)/(2*target)
        if factor <= 1.6:
            raw = decode(min(1.6, factor*1.04 + .025))
        if len(raw) > 2*target:
            raise ValueError("Narration exceeds its cue. Shorten it, extend timing or raise --rate.")
    return raw


def silence(dst, count):
    while count > 0:
        n = min(HZ, count)
        dst.writeframesraw(bytes(2*n))
        count -= n


def record(path, segments, voice, rate, fps):
    spans = []
    with wave.open(str(path), "wb") as dst:
        dst.setparams((1, 2, HZ, 0, "NONE", "not compressed"))
        for index, (start, end, text) in enumerate(segments, 1):
            first = round(start*fps)
            last = round(end*fps) if end is not None else None
            if last is not None and last <= first:
                raise ValueError(f"Cue {index} is shorter than one video frame")
            begin = round(first*HZ/fps)
            target = round(last*HZ/fps) - begin if last is not None else None
            try:
                raw = synthesize(path.parent, text, voice, rate, target)
            except ValueError as exc:
                raise ValueError(f"Cue {index}: {exc}") from exc
            silence(dst, begin-dst.getnframes())
            dst.writeframesraw(raw)
            if last is None:
                last = math.ceil(dst.getnframes()*fps/HZ)
            silence(dst, round(last*HZ/fps)-dst.getnframes())
            spans.append((first/fps, (last-first)/fps))
    return spans


def make(script, out, *, language=None, voice=None, rate=175, project=None, at=0):
    if not 80 <= rate <= 400 or not 0 <= at <= 86400 or (at and not project):
        raise ValueError("Choose 80–400 words per minute. --at requires a project and 0–86400 seconds.")
    out = out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a fresh output directory: {out}")
    data = None
    fps = FPS
    if project:
        src = project.expanduser().resolve(strict=True)
        data = json.loads(src.read_text(encoding="utf-8"))
        validate(data, src.parent, allow_empty=True)
        fps = data.get("fps", FPS)
        used = {c["track"] for c in data["clips"]}
        if len(used) >= 32:
            raise ValueError("Free one track for the new voiceover")
        track = next(i for i in range(32) if i not in used)
        ids = {c["id"] for c in data["clips"]}
        for clip in data["clips"]:
            if clip.get("path"):
                clip["path"] = os.path.relpath((src.parent/clip["path"]).resolve(), out.resolve())
    lines = cues(script.expanduser())
    selected = choose_voice(language or (None if voice else "en-US"), voice)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        wav = work/"voiceover.wav"
        spans = record(wav, lines, selected["name"], rate, fps)
        files = [wav]
        if data is not None:
            number = 1
            for offset, duration in spans:
                while f"voice-{number}" in ids:
                    number += 1
                data["clips"].append(dict(id=f"voice-{number}", kind="audio", track=track, role="voice",
                                          at=round((at+offset)*fps)/fps, offset=offset,
                                          duration=duration, path=wav.name, volume=1))
                number += 1
            validate(data, work)
            timeline = work/"project.json"
            timeline.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
            files.append(timeline)
        out.mkdir()
        for file in files:
            file.rename(out/file.name)
    return dict(voice=selected, cues=len(spans), files=[str(out/f.name) for f in files])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    listing = modes.add_parser("list", help="List installed voices")
    create = modes.add_parser("make", help="Write voiceover.wav and optionally project.json")
    for mode in (listing, create):
        mode.add_argument("--language", help="Language or locale, e.g. ru, en-GB")
    create.add_argument("script", type=Path)
    create.add_argument("--voice", help="Exact name from list")
    create.add_argument("--rate", type=int, default=175, help="Words per minute")
    create.add_argument("--project", type=Path, help="Existing v2 project to extend")
    create.add_argument("--at", type=float, default=0, help="Timeline placement in seconds")
    create.add_argument("-o", "--out", required=True, type=Path)
    args = vars(parser.parse_args())
    action = args.pop("action")
    try:
        result = voices(**args) if action == "list" else make(**args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
