"""Single byte ranges for local media previews, using only the standard library."""
import re


def bounds(value, length):
    """Convert a single HTTP Range header to a half-open interval."""
    if value is None:
        return 0, length
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", value.strip())
    if not match or not any(match.groups()):
        raise ValueError("Invalid byte range")
    start, last = match.groups()
    if start:
        a = int(start)
        b = min(length, int(last) + 1) if last else length
    else:
        a, b = max(0, length - int(last)), length
    if a >= b:
        raise ValueError("Range outside file")
    return a, b


def copy_bytes(src, dest, length):
    """Stream exactly the promised number of bytes, stopping at the range end."""
    while length:
        chunk = src.read(min(length, 256 * 1024))
        if not chunk:
            raise ValueError("Incomplete file")
        dest.write(chunk)
        length -= len(chunk)
