"""Read one original take as bounded, mono signed PCM for delivery comparisons."""
from array import array
import os
from pathlib import Path
import subprocess
import sys


RATE = 8000
MAX_SECONDS = 30
MAX_TIMESTAMP = (2**63 - 1) // 1_000_000  # FFmpeg stores microseconds in int64.
FORMATS = "mov,matroska,webm,avi,mpeg,mpegts,mpegvideo,wav,aiff,flac,ogg,mp3,aac"


def decode(path, start_seconds, end_seconds):
    """Decode [start, end) on the source timeline. Reject gaps instead of padding."""
    for value in (start_seconds, end_seconds):
        if type(value) not in (float, int) or not 0 <= value < MAX_TIMESTAMP:
            raise ValueError("Take times must fit the non-negative FFmpeg timestamp range.")
    if not 0 < end_seconds - start_seconds <= MAX_SECONDS + 1e-9:
        raise ValueError("Select a take of at most 30 seconds.")
    first = round(start_seconds * RATE)
    count = round(end_seconds * RATE) - first
    if not 0 < count <= MAX_SECONDS * RATE:
        raise ValueError("Invalid take sample count.")
    if not isinstance(path, (str, os.PathLike)) or not Path(path).is_file():
        raise ValueError("Expected local media with a regular audio stream.")
    # Seek on the input, then trim on the output timeline. Both the time and
    # sample limits matter when a stream starts late or has broken timestamps.
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-protocol_whitelist", "file", "-format_whitelist", FORMATS,
        "-ss", f"{first / RATE:.6f}", "-i", str(Path(path).absolute()),
        "-map", "0:a:0", "-t", f"{count / RATE:.6f}",
        "-af", f"aresample={RATE},atrim=end_sample={count}",
        "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-fs", str(count * 2), "pipe:1",
    ]
    try:
        data = subprocess.run(command, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=30).stdout
    except subprocess.SubprocessError as exc:
        raise ValueError("Could not decode take audio.") from exc
    # Source cues are rounded to the nearest frame on the 30 fps transcript
    # clock. At EOF up to half a frame may legitimately fall past the audio.
    if not data or len(data) % 2 or not 0 <= count - len(data) // 2 <= (RATE + 59) // 60:
        raise ValueError("Incomplete take audio.")
    samples = array("h", data)
    if sys.byteorder == "big":
        samples.byteswap()
    if not any(samples):
        raise ValueError("Silent take audio.")
    return samples
