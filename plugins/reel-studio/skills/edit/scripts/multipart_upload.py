"""Receive resumable media uploads or send a local file to the loopback Video API."""
import argparse
import hashlib
import http.client
import json
import os
import re
import secrets
import stat
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

BLOCK = 1024 ** 2
PART_SIZE = 16 * BLOCK
MAX_BYTES = 10 * 1024 ** 3
MAX_ACTIVE = 16
EXTENSIONS = {"mp4", "mov", "webm", "png", "jpg", "wav", "mp3", "m4a", "srt"}


class UploadError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _validate(filename, size):
    if (not isinstance(filename, str) or not filename.isprintable()
            or not 1 <= len(filename) <= 255 or any(c in filename for c in "/\\:")):
        raise UploadError(400, "Provide one media filename without a directory")
    ext = Path(filename).suffix[1:].lower()
    if ext == "jpeg":
        ext = "jpg"
    if ext not in EXTENSIONS:
        raise UploadError(415, "Unsupported extension")
    if type(size) is not int or size < 1:
        raise UploadError(400, "Expected a positive byte count")
    if size > (BLOCK if ext == "srt" else MAX_BYTES):
        raise UploadError(413, "File too large")
    return ext


def _digest(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch("[0-9a-fA-F]{64}", value):
        raise UploadError(400, "Expected a SHA-256 hex digest")
    return value.lower()


def _blocks(stream, length):
    while length:
        limit = min(BLOCK, length)
        data = stream.read(limit)
        if not data or len(data) > limit:
            raise UploadError(400, "Incomplete or invalid part")
        yield data
        length -= len(data)


class _Upload:
    def __init__(self, key, filename, size, sha256, name, identity):
        self.meta = dict(upload_id=key, filename=filename, size=size, sha256=sha256,
                         part_size=PART_SIZE, received=0, next_part=1)
        self.name = name
        self.identity = identity
        self.whole = hashlib.sha256()
        self.parts = []
        self.lock = threading.Lock()


class UploadStore:
    """One store per private server session. Only server-generated names touch disk."""

    def __init__(self, root):
        root = Path(root)
        if root.is_symlink() or root.parent.is_symlink():
            raise UploadError(400, "Unsafe upload directory")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = root.resolve(strict=True)
        self.identity = self.root.stat()
        self.pending = {}
        self.lock = threading.Lock()

    @contextmanager
    def _directory(self):
        fd = os.open(self.root, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if not os.path.samestat(self.identity, os.fstat(fd)):
                raise UploadError(409, "Upload directory changed")
            yield fd
        finally:
            os.close(fd)

    def create(self, filename, size, sha256=None):
        ext = _validate(filename, size)
        digest = _digest(sha256)
        with self.lock, self._directory() as folder:
            if len(self.pending) >= MAX_ACTIVE:
                raise UploadError(429, "Too many unfinished uploads")
            key = secrets.token_hex(16)
            name = key + "." + ext
            with os.fdopen(os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                                   0o600, dir_fd=folder), "wb") as target:
                upload = _Upload(key, filename, size, digest, name, os.fstat(target.fileno()))
            self.pending[key] = upload
            return upload.meta.copy()

    @contextmanager
    def _access(self, key):
        with self.lock:
            if not isinstance(key, str) or key not in self.pending:
                raise UploadError(404, "Unknown upload")
            upload = self.pending[key]
            if not upload.lock.acquire(blocking=False):
                raise UploadError(409, "Upload is busy")
        try:
            with self._directory() as folder:
                info = os.stat(upload.name, dir_fd=folder, follow_symlinks=False)
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or not os.path.samestat(upload.identity, info)):
                    raise UploadError(409, "Staging file changed")
                yield upload, folder
        finally:
            upload.lock.release()

    def status(self, upload_id):
        with self._access(upload_id) as (upload, _):
            return upload.meta.copy()

    @staticmethod
    def _open(upload, folder):
        fd = os.open(upload.name, os.O_RDWR | os.O_NOFOLLOW, dir_fd=folder)
        info = os.fstat(fd)
        if (not os.path.samestat(upload.identity, info) or info.st_nlink != 1
                or info.st_size != upload.meta["received"]):
            os.close(fd)
            raise UploadError(409, "Staging file changed")
        return os.fdopen(fd, "r+b")

    def put(self, upload_id, part_number, stream, length, sha256=None):
        digest = _digest(sha256)
        with self._access(upload_id) as (upload, folder):
            meta = upload.meta
            if type(part_number) is not int or not 1 <= part_number <= meta["next_part"]:
                raise UploadError(409, "Send parts in order starting at 1")
            expected = min(PART_SIZE, meta["size"] - (part_number - 1) * PART_SIZE)
            if type(length) is not int or length <= 0 or length != expected:
                raise UploadError(400, "Part has the wrong length")
            retry = part_number < meta["next_part"]
            part = hashlib.sha256()
            whole = upload.whole.copy()
            with self._open(upload, folder) as target:
                if not retry:
                    space = os.fstatvfs(folder)
                    if space.f_bavail * space.f_frsize < length + 64 * BLOCK:
                        raise UploadError(507, "Insufficient free space")
                    target.seek(meta["received"])
                try:
                    for data in _blocks(stream, length):
                        part.update(data)
                        if not retry:
                            target.write(data)
                            whole.update(data)
                    actual = part.hexdigest()
                    if digest and digest != actual:
                        raise UploadError(400, "Part checksum mismatch")
                    if retry and upload.parts[part_number - 1] != actual:
                        raise UploadError(409, "Part already contains different bytes")
                    target.flush()
                except Exception:
                    if not retry:
                        target.truncate(meta["received"])
                    raise
            if not retry:
                upload.parts.append(actual)
                upload.whole = whole
                meta["received"] += length
                meta["next_part"] += 1
            return meta.copy()

    def complete(self, upload_id):
        """Hand off one verified file. The caller must inspect and move or unlink it."""
        with self._access(upload_id) as (upload, folder):
            meta = upload.meta
            if meta["received"] != meta["size"]:
                raise UploadError(409, "Upload is incomplete")
            expected = upload.whole.hexdigest()
            if meta["sha256"] and expected != meta["sha256"]:
                raise UploadError(409, "File checksum mismatch. Abort and restart the upload")
            staged = hashlib.sha256()
            with self._open(upload, folder) as source:
                for data in _blocks(source, meta["size"]):
                    staged.update(data)
            if staged.hexdigest() != expected:
                raise UploadError(409, "Staged bytes changed")
            with self.lock:
                del self.pending[upload_id]
            return self.root / upload.name

    def abort(self, upload_id):
        with self._access(upload_id) as (upload, folder):
            os.unlink(upload.name, dir_fd=folder)
            with self.lock:
                del self.pending[upload_id]
            return {"upload_id": upload_id, "aborted": True}


def _request(port, path, body=None, length=None, digest=None):
    token = os.environ.get("REEL_API_TOKEN", "")
    if not re.fullmatch("[a-zA-Z0-9_-]{32,128}", token):
        raise ValueError("Set REEL_API_TOKEN for the active Video API")
    headers = {"Authorization": "Bearer " + token}
    if length is not None:
        headers.update({"Content-Type": "application/octet-stream", "Content-Length": str(length),
                        "X-Part-SHA256": digest})
    elif body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=300)
    try:
        conn.request("GET" if body is None else "POST", "/v1/uploads" + path, body, headers)
        response = conn.getresponse()
        if response.status not in (200, 201):
            raise ValueError(f"Upload request failed with HTTP {response.status}")
        return json.loads(response.read(8192))
    finally:
        conn.close()


def _resource(key):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Expected an upload ID")
    return "/" + key


def send(path, port, resume=None):
    """Fingerprint before sending. A resumed transfer must match the original file."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("Choose a regular media file")
    with path.open("rb") as source:
        size = os.fstat(source.fileno()).st_size
        _validate(path.name, size)
        whole = hashlib.sha256()
        hashes = []
        for offset in range(0, size, PART_SIZE):
            part = hashlib.sha256()
            for data in _blocks(source, min(size - offset, PART_SIZE)):
                whole.update(data)
                part.update(data)
            hashes.append(part.hexdigest())
        details = dict(filename=path.name, size=size, sha256=whole.hexdigest())
        state = (_request(port, _resource(resume)) if resume is not None
                 else _request(port, "", details))
        base = _resource(state["upload_id"])
        first = state["next_part"]
        if (any(state[k] != v for k, v in details.items()) or state["part_size"] != PART_SIZE
                or (resume and resume != state["upload_id"]) or type(first) is not int
                or not 1 <= first <= len(hashes) + 1):
            raise ValueError("This upload does not match the selected file")
        print("Upload ID", state["upload_id"], file=sys.stderr, flush=True)
        source.seek(min(size, (first - 1) * PART_SIZE))
        for number in range(first, len(hashes) + 1):
            length = min(PART_SIZE, size - source.tell())
            _request(port, f"{base}/parts/{number}", _blocks(source, length), length, hashes[number - 1])
        return _request(port, base + "/complete", {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--port", type=int, default=8766)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--resume", metavar="UPLOAD_ID")
    action.add_argument("--abort", metavar="UPLOAD_ID")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or (args.file is None) != (args.abort is not None):
        parser.error("Choose a valid port and provide either a file or --abort UPLOAD_ID")
    try:
        if args.abort is not None:
            result = _request(args.port, _resource(args.abort) + "/abort", {})
        else:
            result = send(args.file, args.port, args.resume)
        print(json.dumps(result))
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
