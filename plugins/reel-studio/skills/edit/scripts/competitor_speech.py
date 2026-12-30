"""Extract opening or full speech from timed captions or the local speech kit."""
import json
import os
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import transcribe
from captions import read_srt

MAX_AUDIO_SECONDS = 600
MISSING = "No timed speech available. Supply SRT or word timings."
AUTOMATIC = "Check automatic transcription against the clip."


def _cues(path):
    """Keep milliseconds for SRT and native source seconds for Whisper words."""
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError
        is_srt = path.suffix.lower() == ".srt"
        if is_srt:
            rows = ((a / 1000, b / 1000, t) for a, b, t in read_srt(path, fps=1000))
        elif path.suffix.lower() == ".json":
            words = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(words, list):
                raise ValueError
            rows = ((w["start"], w["end"], w["text"]) for w in words)
        else:
            raise ValueError
        result = []
        previous = None
        length = 0
        for start, end, text in rows:
            if (type(start) not in (int, float) or type(end) not in (int, float)
                    or not 0 <= start <= end <= 86400 or (previous is not None and start < previous)
                    or not isinstance(text, str) or not text.strip() or len(text) > 4096
                    or "\0" in text or (is_srt and "-->" in text)):
                raise ValueError
            text.encode("utf-8")
            previous = start
            if start < 3:
                length += len(text)
                if length > 4096:
                    raise ValueError
            result.append((float(start), float(end), " ".join(text.split())))
        if previous is None:
            raise ValueError
        return result
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ValueError("Invalid transcript. Supply ordered UTF-8 SRT or timed words JSON "
                         "(start, end, text) up to 2 MiB.") from None


def _speech(entry, out_dir, language, *, full):
    """Prefer explicit local timings. Never infer speech from a post caption."""
    if entry.get("transcript"):
        return "transcript", _cues(entry["transcript"]), None
    clip = entry.get("clip")
    if not clip:
        return "missing", [], MISSING
    model = transcribe.DATA / "models" / "base"
    if not all((model / f).is_file() for f in ("model.bin", "tokenizer.json", "config.json")):
        return "missing", [], "Local Whisper model unavailable. Supply SRT or word timings."
    python = transcribe.SPEECH / "bin" / "python"
    try:
        if clip.is_symlink() or not clip.is_file():
            return "missing", [], "Local clip unavailable."
        with tempfile.TemporaryDirectory(dir=out_dir) as folder:
            work = Path(folder).resolve()
            wav, words = work / "audio.wav", work / "words.json"
            env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home()),
                   "TMPDIR": str(work), "HF_HUB_OFFLINE": "1"}
            # Keep context past the opener. For full speech, decode one extra
            # second to detect over-limit audio even with bad duration metadata.
            limit = MAX_AUDIO_SECONDS + 1 if full else 6
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-n", *(["-xerror"] if full else []),
                "-protocol_whitelist", "file",
                "-format_whitelist", "mov,matroska,webm",
                "-i", str(clip.resolve()), "-map", "0:a:0", "-t", str(limit), "-map_metadata", "-1",
                "-af", "aresample=16000:async=1:first_pts=0", "-ac", "1", "-ar", "16000",
                "-c:a", "pcm_s16le", str(wav)
            ], check=True, timeout=45 if full else 15, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if full:
                with wave.open(str(wav), "rb") as audio:
                    if not audio.getnframes():
                        return "missing", [], "Empty audio track. Supply SRT or word timings."
                    if audio.getnframes() > MAX_AUDIO_SECONDS * audio.getframerate():
                        return "missing", [], (f"Audio exceeds {MAX_AUDIO_SECONDS} seconds. "
                                               "Supply SRT or word timings for the full clip.")
            subprocess.run([
                str(python) if python.is_file() else sys.executable, "-I", "-B",
                str(Path(transcribe.__file__).resolve()), str(wav), "--words", str(words),
                *(["--language", language] if language else [])
            ], check=True, timeout=600 if full else 90, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "whisper", _cues(words), AUTOMATIC
    except subprocess.TimeoutExpired:
        return "missing", [], "Local transcription timed out. Supply SRT or word timings."
    except (OSError, subprocess.SubprocessError, ValueError, EOFError, wave.Error):
        return "missing", [], "No local transcription. Check audio, FFmpeg and the speech kit."


def _opening(source, cues):
    if source == "missing":
        return dict(source=source, text="", start=None, end=None, note=MISSING)
    cues = [cue for cue in cues if cue[0] < 3]
    if not cues:
        return dict(source=source, text="", start=None, end=None,
                    note="No speech cues start before 3 seconds.")
    return dict(source=source, text=" ".join(t for _, _, t in cues), start=cues[0][0],
                end=max(b for _, b, _ in cues),
                note=AUTOMATIC if source == "whisper" else "")


def opening(entry, out_dir, stem, language=None):
    """Return full cues starting before 3 s, preserving their actual end times."""
    source, cues, _ = _speech(entry, out_dir, language, full=False)
    return _opening(source, cues)


def full_speech(entry, out, stem, language=None):
    """Save all cues privately and derive the opening from the same transcription."""
    if (out.is_symlink() or not out.is_dir() or not isinstance(stem, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", stem)):
        raise ValueError("Use a local output directory and a simple transcript stem.")
    source, cues, note = _speech(entry, out, language, full=True)
    evidence = dict(file=None, source=source, note=note, cue_count=len(cues))
    if cues:
        target = out / (stem + ".transcript.json")
        rows = [dict(start=a, end=b, text=text) for a, b, text in cues]
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(rows, file, ensure_ascii=False, allow_nan=False, indent=2)
                file.write("\n")
        except OSError:
            target.unlink(missing_ok=True)
            raise
        evidence["file"] = target.name
    return _opening(source, cues), evidence
