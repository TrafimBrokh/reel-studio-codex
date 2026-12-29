"""Generate local, timestamped Markdown and short SRT cues from a video or audio file.

Adapted from Aiden Johnston's Reel Studio transcribe.py (MIT). Run
`sh setup-speech.sh` once. The recognizer works offline after setup.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(os.environ.get("REEL_STUDIO_ROOT") or Path.cwd()).resolve()
DATA = Path.home() / ".local/share/reel-studio"
SPEECH = DATA / "speech"
SETUP = Path(__file__).with_name("setup-speech.sh")


def mmss(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


def srt_stamp(milliseconds):
    seconds, ms = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def chunks(words):
    """Split a phrase into 2–4 word groups, avoiding a single trailing word."""
    i = 0
    while i < len(words):
        remaining = len(words) - i
        take = remaining if remaining <= 4 else 3
        yield words[i:i + take]
        i += take


def cues(segments):
    phrase = []
    for segment in segments:
        for word in segment.words or []:
            if not word.word.strip():
                continue
            if phrase and (word.start - phrase[-1].end >= 0.5
                           or phrase[-1].word.rstrip().endswith((".", "!", "?", "…"))):
                yield from chunks(phrase)
                phrase = []
            phrase.append(word)
    yield from chunks(phrase)


def render_srt(segments, duration):
    # Keep even rounded/zero-length Whisper words visible for at least one frame.
    # A final word at EOF can share the previous cue instead of disappearing.
    min_ms = 80
    limit = round(duration * 1000)
    if limit < min_ms:
        return ""
    result = []
    for group in cues(segments):
        text = " ".join(w.word.strip() for w in group)
        latest = result[-1][1] if result else 0
        if limit - latest < min_ms:
            start, _, previous = result.pop()
            result.append((start, limit, previous + " " + text))
            continue
        start = max(latest, min(limit - min_ms, round(group[0].start * 1000)))
        end = min(limit, max(start + min_ms, round(group[-1].end * 1000)))
        result.append((start, end, text))
    return "\n".join(
        f"{i}\n{srt_stamp(start)} --> {srt_stamp(end)}\n{text}\n"
        for i, (start, end, text) in enumerate(result, start=1)
    )


def word_timings(segments):
    """Keep source times in seconds before grouping words into SRT cues."""
    return [dict(start=round(float(word.start), 6), end=round(float(word.end), 6),
                 text=word.word.strip())
            for segment in segments for word in segment.words or [] if word.word.strip()]


def render_script(segments, source, language, duration):
    lines = [
        f"# Transcript of {source.name}",
        "",
        "> Automatic transcription. Check names and numbers against the recording.",
        "",
        f"- Source file `{source}`",
        f"- Language `{language}`",
        f"- Duration {mmss(duration)}",
        "",
        "## Spoken beats",
        "",
    ]
    beats = [f"[{mmss(s.start)}] {s.text.strip()}" for s in segments if s.text.strip()]
    return "\n".join(lines + (beats or ["_No speech detected._"])) + "\n"


def local_path(value):
    return ROOT / Path(value).expanduser()


def audio_samples(path):
    """Decode the first audio stream to Whisper's 16 kHz mono input via FFmpeg."""
    import numpy as np

    decoded = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0",
         "-af", "aresample=16000:async=1:first_pts=0", "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"],
        capture_output=True,
    )
    if decoded.returncode or not decoded.stdout:
        raise ValueError(decoded.stderr.decode(errors="replace").strip() or "empty audio track")
    return np.frombuffer(decoded.stdout, dtype="<f4")


def main():
    parser = argparse.ArgumentParser(description="Transcribe a local clip and optionally write SRT subtitles.")
    parser.add_argument("video", type=local_path)
    parser.add_argument("--out", type=local_path, help="Markdown transcript path (also printed to stdout)")
    parser.add_argument("--srt", type=local_path, help="UTF-8 subtitle output in the input clip's timebase")
    parser.add_argument("--words", type=local_path, help="Word timing JSON in source seconds for karaoke")
    parser.add_argument("--model", default="base", help="Installed model name or local CTranslate2 model directory")
    parser.add_argument("--language", help="Language code (e.g. ru or en). Omit to detect automatically.")
    args = parser.parse_args()
    if not args.video.is_file():
        parser.error(f"file not found: {args.video}")
    outputs = [p for p in (args.out, args.srt, args.words) if p]
    if len({p.resolve() for p in outputs + [args.video]}) != len(outputs) + 1:
        parser.error("use distinct input, Markdown, SRT and word timing paths")
    for path in outputs:
        if path.exists() or path.is_symlink():
            parser.error(f"choose a new path, output already exists: {path}")

    model_dir = DATA / "models" / args.model
    if not model_dir.is_dir():
        model_dir = local_path(args.model)
    if not all((model_dir / name).is_file() for name in ("model.bin", "tokenizer.json", "config.json")):
        parser.error(f"missing local model {args.model}. To install multilingual base, run sh \"{SETUP}\"")
    python = SPEECH / "bin/python"
    if python.is_file() and Path(sys.prefix).resolve() != SPEECH.resolve():
        os.execv(str(python), [str(python), "-I", str(Path(__file__).resolve()), *sys.argv[1:]])

    os.environ["HF_HUB_OFFLINE"] = "1"
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        parser.error(f"{exc}. Install speech dependencies with sh \"{SETUP}\"")

    try:
        model = WhisperModel(str(model_dir), device="cpu", compute_type="auto", local_files_only=True)
        stream, info = model.transcribe(
            audio_samples(args.video), language=args.language, vad_filter=True, word_timestamps=True,
            condition_on_previous_text=False,
        )
        segments = list(stream)
    except Exception as exc:
        parser.error(f"transcription failed: {exc}")
    script = render_script(segments, args.video, info.language, info.duration)
    subtitles = render_srt(segments, info.duration)
    words = word_timings(segments) if args.words else []
    if (args.srt and not subtitles) or (args.words and not words):
        parser.error("no timed speech detected. Check the audio track and language.")
    written = []
    try:
        for path, content in ((args.out, script), (args.srt, subtitles),
                              (args.words, json.dumps(words, ensure_ascii=False, indent=2) + "\n")):
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("x", encoding="utf-8") as file:
                    written.append(path)
                    file.write(content)
    except OSError as exc:
        for path in written:
            path.unlink(missing_ok=True)
        parser.error(str(exc))
    for path in written:
        print(f"Wrote {path}", file=sys.stderr)
    sys.stdout.write(script)


if __name__ == "__main__":
    main()
