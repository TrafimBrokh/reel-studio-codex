"""Discover a Gemini credential locally. Only an approved review reads Keychain data."""
import os
import re
import subprocess
import sys


ACCOUNT = "GEMINI_API_KEY"
SERVICE = "reel-studio.gemini"
SETUP = "Откройте Connect-Gemini.command на Mac или задайте GEMINI_API_KEY в окружении."


def _valid(value):
    return bool(re.fullmatch(r"[A-Za-z0-9._-]{1,256}", value))


def _keychain(*, read=False):
    if sys.platform != "darwin":
        return None
    cmd = ["/usr/bin/security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT]
    if read:
        cmd.append("-w")
    try:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                stdout=subprocess.PIPE if read else subprocess.DEVNULL,
                                env={"HOME": str(os.path.expanduser("~"))}, timeout=45 if read else 3)
    except (OSError, subprocess.SubprocessError):
        return None
    return result if result.returncode == 0 else None


def available():
    """Report only metadata to the editor. An explicit empty environment value disables lookup."""
    if ACCOUNT in os.environ:
        return _valid(os.environ[ACCOUNT].strip())
    return _keychain() is not None


def for_review(*, allow_upload):
    if allow_upload is not True:
        raise ValueError("Подтвердите отправку видео и звука в Google Gemini.")
    if ACCOUNT in os.environ:
        value = os.environ[ACCOUNT].strip()
        if not _valid(value):
            raise ValueError("Проверьте GEMINI_API_KEY. Удалите переменную для доступа к Связке ключей.")
        return value
    result = _keychain(read=True)
    if result is None:
        raise ValueError("Не удалось получить ключ Gemini. " + SETUP)
    try:
        value = result.stdout.decode("ascii").rstrip("\r\n")
    except UnicodeError:
        raise ValueError(SETUP) from None
    if not _valid(value):
        raise ValueError(SETUP)
    return value
