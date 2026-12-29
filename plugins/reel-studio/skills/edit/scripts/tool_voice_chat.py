"""Turn a bounded mono PCM recording into an editable chat draft, entirely offline."""
import base64
import binascii
import json
import os
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

from transcribe import DATA, SPEECH

MAX_SECONDS = 20
TRANSCRIBE = Path(__file__).with_name("transcribe.py").resolve()
RECOGNIZER = threading.BoundedSemaphore(1)


def _pcm(data):
    rate = data.get("rate")
    if type(rate) is not int or not 8000 <= rate <= 192000:
        raise ValueError("Неподдерживаемая частота записи.")
    audio = data.get("pcm")
    limit = rate * MAX_SECONDS * 2
    if not isinstance(audio, str) or len(audio) > 4 * ((limit + 2) // 3):
        raise ValueError("Запишите команду длиной до 20 секунд.")
    try:
        raw = base64.b64decode(audio, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Повреждённая запись.") from exc
    if len(raw) % 2 or not rate // 2 <= len(raw) <= limit:
        raise ValueError("Запишите команду длиной от 0,25 до 20 секунд.")
    return rate, raw


def _recognize(rate, raw, language):
    python = SPEECH / "bin/python"
    model = DATA / "models/base"
    if not python.is_file() or not all((model / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")):
        raise ValueError("Для голосового ввода установите локальную модель через setup-speech.sh.")
    # Only the sample bytes come from the client. Build a fresh WAV with a trusted
    # header so the decoder never receives user paths, playlists or containers.
    with tempfile.TemporaryDirectory(prefix="reel-voice-") as directory:
        audio, words = Path(directory) / "command.wav", Path(directory) / "words.json"
        with wave.open(str(audio), "wb") as file:
            file.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            file.writeframes(raw)
        command = [str(python), "-I", "-B", str(TRANSCRIBE), str(audio), "--words", str(words)]
        if language != "auto":
            command.extend(["--language", language])
        try:
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                timeout=60, env=dict(os.environ, HF_HUB_OFFLINE="1", OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1"),
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Распознавание заняло больше минуты. Запишите короткую команду.") from exc
        if result.returncode:
            if b"no timed speech" in result.stderr:
                raise ValueError("Не удалось разобрать речь. Проверьте микрофон и повторите команду.")
            raise ValueError("Не удалось распознать речь. Проверьте FFmpeg и установку через setup-speech.sh.")
        items = json.loads(words.read_text(encoding="utf-8"))
        text = " ".join(item["text"].strip() for item in items).strip()
        if not text:
            raise ValueError("Не удалось разобрать речь. Повторите команду.")
        return text


def handle(session, data):
    language = data.get("language", "auto")
    if language not in ("auto", "ru", "en"):
        raise ValueError("Выберите язык диктовки.")
    rate, raw = _pcm(data)
    if not RECOGNIZER.acquire(blocking=False):
        raise ValueError("Ещё распознаю предыдущую запись. Повторите через несколько секунд.")
    try:
        return {"text": _recognize(rate, raw, language)}
    finally:
        RECOGNIZER.release()
