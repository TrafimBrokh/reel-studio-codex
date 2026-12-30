"""Extract opening speech from timed captions or the optional local speech kit."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import transcribe
from captions import read_srt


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


def _whisper(clip, out_dir, stem, language):
    model = transcribe.DATA / "models" / "base"
    if not all((model / f).is_file() for f in ("model.bin", "tokenizer.json", "config.json")):
        return None
    python = transcribe.SPEECH / "bin" / "python"
    try:
        with tempfile.TemporaryDirectory(dir=out_dir, prefix=stem + "-") as folder:
            work = Path(folder).resolve()
            wav, words = work / "audio.wav", work / "words.json"
            env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home()),
                   "TMPDIR": str(work), "HF_HUB_OFFLINE": "1"}
            # Only pass a short, decoded local WAV to the recognizer. Allow context
            # past the cutoff so the last word of the opener isn't clipped.
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file",
                "-format_whitelist", "mov,matroska,webm",
                "-i", str(clip.resolve()), "-map", "0:a:0", "-t", "6",
                "-af", "aresample=16000:async=1:first_pts=0", "-ac", "1", "-ar", "16000", str(wav)
            ], check=True, timeout=15, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run([
                str(python) if python.is_file() else sys.executable, "-I", "-B",
                str(Path(transcribe.__file__).resolve()), str(wav), "--words", str(words),
                *(["--language", language] if language else [])
            ], check=True, timeout=90, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return _cues(words)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def opening(entry, out_dir, stem, language=None):
    """Return full cues starting before 3 s, preserving their actual end times."""
    if entry.get("transcript"):
        source, cues = "transcript", _cues(entry["transcript"])
    else:
        cues = _whisper(entry["clip"], out_dir, stem, language) if entry.get("clip") else None
        if cues is None:
            return dict(source="missing", text="", start=None, end=None,
                        note="No timed speech available. Supply SRT or word timings.")
        source = "whisper"
    if not cues:
        return dict(source=source, text="", start=None, end=None,
                    note="No speech cues start before 3 seconds.")
    return dict(source=source, text=" ".join(t for _, _, t in cues), start=cues[0][0],
                end=max(b for _, b, _ in cues),
                note="Check automatic transcription against the clip." if source == "whisper" else "")
