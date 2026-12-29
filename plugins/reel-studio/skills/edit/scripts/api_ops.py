"""Per-session controls for local Video API submissions."""
import copy
import hashlib
import json
import re
import threading
import time

DAY = 24 * 60 * 60


class Conflict(ValueError):
    """The client reused an identifier for incompatible work."""


class ApiOps:
    def __init__(self, root):
        self.root = root
        self._changed = threading.Condition()
        self._pending = {}
        self._accepted = {}

    def submit(self, key, route, data, create):
        """Return the original acceptance receipt on a retry, even during rendering."""
        if key is None:
            return create()
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", key):
            raise ValueError("Invalid Idempotency-Key")
        encoded = json.dumps([route, data], allow_nan=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(encoded.encode()).digest()
        with self._changed:
            # Coalesce simultaneous identical requests without holding the render lock.
            while key in self._pending:
                if self._pending[key] != digest:
                    raise Conflict("Idempotency-Key already in use for another request")
                self._changed.wait()
            now = time.monotonic()
            self._accepted = {k: v for k, v in self._accepted.items() if v[0] > now}
            if key in self._accepted:
                _, saved_digest, receipt = self._accepted[key]
                if digest != saved_digest:
                    raise Conflict("Idempotency-Key already used for another request")
                return copy.deepcopy(receipt)
            self._pending[key] = digest

        try:
            job = create()
            with self._changed:
                self._accepted[key] = (time.monotonic() + DAY, digest, copy.deepcopy(job))
            return job
        finally:
            # Invalid or rejected submissions do not consume their key.
            with self._changed:
                del self._pending[key]
                self._changed.notify_all()
