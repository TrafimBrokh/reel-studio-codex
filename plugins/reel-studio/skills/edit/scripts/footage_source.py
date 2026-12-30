"""Temporarily stage a single authorized, audio-free original from an exact host."""
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import unquote

import stream_import


@contextmanager
def direct_video(url: str, host: str, max_bytes: int) -> Iterator[Path]:
    """Confirm rights and absence of audio before calling. Validate with prepare_video before use."""
    if type(max_bytes) is not int or not 1 <= max_bytes <= stream_import.LIMIT:
        raise ValueError("Choose a positive download limit up to 10 GiB")
    if not isinstance(host, str) or not host.isascii():
        raise ValueError("Provide one exact allowed hostname")
    try:
        source = stream_import._split(url, {host.lower()})
    except ValueError:
        raise ValueError("Use a direct HTTPS video URL on the exact allowed host") from None
    suffix = Path(unquote(source.path).split("/")[-1]).suffix.lower()
    if (source.hostname in {"drive.google.com", "www.dropbox.com", "dropbox.com"}
            or suffix not in {".mp4", ".mov", ".webm"}):
        raise ValueError("Use a direct MP4, MOV or WebM original")

    with tempfile.TemporaryDirectory(prefix="footage-") as folder:
        target = Path(folder) / ("original" + suffix)
        route = source.path + ("?" + source.query if source.query else "")
        # Use the pinned public connection directly. Never enter cloud OAuth flows.
        try:
            with stream_import._response(source.hostname, route) as response:
                mime = (response.getheader("Content-Type") or "").split(";")[0].strip().lower()
                if mime not in {"", "application/octet-stream", "application/mp4",
                                "video/mp4", "video/quicktime", "video/webm"}:
                    raise ValueError("Unexpected content type")
                stream_import._copy(response, target, None, max_bytes)
        except (OSError, ValueError):
            raise ValueError("Cannot fetch direct video. Check access, file type and size limit") from None
        yield target
