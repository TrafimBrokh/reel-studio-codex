"""Inspect local silent footage and publish private, normalized H.264 MP4 files."""

import json
import math
import os
import stat
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path


def _open_regular(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Choose a local regular file without symlinks")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    handle = os.fdopen(fd, "rb", buffering=0)
    if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
        handle.close()
        raise ValueError("Expected a regular file")
    return handle


def _run(handle, program, options, timeout):
    # Keep stdin seekable even for MP4s with a trailing moov atom. Force the
    # demuxer before parsing anything so playlists and image sequences cannot
    # open other files. Neither file names nor media tags become CLI options.
    handle.seek(0)
    header = handle.read(12)
    if header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
        demuxer = ["-f", "mov", "-enable_drefs", "0", "-use_absolute_path", "0"]
    elif header.startswith(b"\x1aE\xdf\xa3"):
        demuxer = ["-f", "matroska"]
    else:
        raise ValueError("Expected a self-contained MP4, MOV, WebM or MKV video")
    handle.seek(0)
    args = [program, "-v", "error", "-threads", "2", "-max_streams", "32",
            "-max_pixels", "67108864", "-protocol_whitelist", "file", *demuxer]
    if program == "ffmpeg":
        args += ["-nostdin", "-xerror", "-n"]
    try:
        return subprocess.run([*args, "-i", "/dev/fd/0", *options], stdin=handle,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              check=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        raise ValueError(f"{program} could not process the local footage") from None


def _inspect(handle, *, original_audio=False):
    fields = ("format=duration:stream=codec_type,codec_name,width,height,duration,"
              "sample_aspect_ratio:stream_disposition=attached_pic,still_image:"
              "stream_side_data=rotation")
    raw = _run(handle, "ffprobe", ["-show_entries", fields, "-of", "json"], 20)
    try:
        info = json.loads(raw)
        streams = info["streams"]
        audio_count = sum(s["codec_type"] == "audio" for s in streams)
        if audio_count and not original_audio:
            raise ValueError("Footage must have no audio tracks, including muted tracks")
        if audio_count > 1:
            raise ValueError("Only one original audio track can be removed")
        if any(any(s["disposition"].values()) for s in streams):
            raise ValueError("Footage must have no attached pictures or still images")
        picture = [s for s in streams if s["codec_type"] != "audio"]
        if len(picture) != 1 or picture[0]["codec_type"] != "video":
            raise ValueError("Expected one video track without subtitles, data or other streams")
        stream = picture[0]
        duration = float(stream.get("duration") or info["format"]["duration"])
        width, height = stream["width"], stream["height"]
        if not math.isfinite(duration) or duration <= 0 or min(width, height) < 2:
            raise ValueError("Invalid video duration or dimensions")
        sar = Fraction((stream.get("sample_aspect_ratio") or "1:1").replace(":", "/"))
        if sar <= 0:
            raise ValueError("Invalid pixel aspect ratio")
        rotation = next((s["rotation"] for s in stream.get("side_data_list", [])
                         if "rotation" in s), 0)
        if rotation % 90:
            raise ValueError("Only right-angle video rotations are supported")
        if rotation % 180:
            width, height, sar = height, width, 1 / sar
        video = dict(duration=duration, width=width, height=height, codec=stream["codec_name"])
        return video, sar, bool(audio_count)
    except (KeyError, TypeError, AttributeError, ZeroDivisionError, json.JSONDecodeError):
        raise ValueError("Incomplete or invalid video metadata") from None


def inspect_video(source: Path) -> dict:
    """Validate a staged file and return duration, oriented pixel dimensions and codec."""
    try:
        with _open_regular(Path(source)) as handle:
            return _inspect(handle)[0]
    except (OSError, TypeError):
        raise ValueError("Cannot read the local footage file") from None


def _dimensions(video, sar):
    # Work in pairs of pixels for yuv420p. Correct non-square pixels by
    # shrinking one axis, keeping both dimensions at or below their source.
    w, h = video["width"], video["height"]
    aspect = sar * w / h
    max_w, max_h = (960, 540) if aspect >= 1 else (540, 960)
    x, y = min(w // 2, max_w), min(h // 2, max_h)
    w = 2 * min(x, round(y * aspect))
    h = 2 * min(y, round(x / aspect))
    if not w or not h:
        raise ValueError("Video is too narrow to normalize")
    return w, h


def _snapshot(source, target, limit):
    # Probe and encode the exact same bytes, even if the source is replaced.
    with _open_regular(source) as handle:
        size = os.fstat(handle.fileno()).st_size
        if not 0 < size <= limit:
            raise ValueError("Source footage is empty or exceeds the byte limit")
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            if target.tell() + len(chunk) > size:
                raise ValueError("Footage changed during import")
            target.write(chunk)
        if target.tell() != size:
            raise ValueError("Footage changed during import")


def prepare_video(source: Path, destination: Path, max_bytes: int, *, original_audio=False) -> dict:
    """Create a private silent MP4. Only opt in for a creator's own recorded audio.

    The caller confirms provenance. When opted in, report whether a track was removed.
    """
    if type(original_audio) is not bool:
        raise ValueError("original_audio must be a boolean")
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("Expected a positive byte limit")
    try:
        destination = Path(destination).absolute()
        if os.path.lexists(destination):
            raise ValueError("Choose a fresh destination for the footage")
        with tempfile.TemporaryDirectory(dir=destination.parent) as work:
            encoded = Path(work) / "clip.mp4"
            with tempfile.TemporaryFile(dir=work, buffering=0) as staged:
                _snapshot(Path(source), staged, max_bytes)
                video, sar, had_audio = _inspect(staged, original_audio=original_audio)
                w, h = _dimensions(video, sar)
                _run(staged, "ffmpeg", [
                    "-map", "0:V:0", "-an", "-map_metadata", "-1", "-map_metadata:s:v", "-1",
                    "-map_chapters", "-1", "-write_tmcd", "0", "-vsync", "0",
                    "-vf", f"scale={w}:{h},setsar=1", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                    "-threads", "2", "-preset", "veryfast", "-crf", "18", "-movflags", "+faststart",
                    "-fs", str(max_bytes + 1), str(encoded),
                ], 180)
            if not 0 < encoded.stat().st_size <= max_bytes:
                raise ValueError("Normalized footage is empty or exceeds the byte limit")
            result = inspect_video(encoded)
            if result.pop("codec") != "h264" or (result["width"], result["height"]) != (w, h):
                raise ValueError("Unexpected normalized video format")
            if original_audio:
                result["hadAudio"] = had_audio
            encoded.chmod(0o600)
            os.link(encoded, destination)
            return result
    except (OSError, TypeError):
        raise ValueError("Cannot read footage or create a fresh local MP4") from None
