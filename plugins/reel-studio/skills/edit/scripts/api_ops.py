"""Per-session controls for local Video API submissions."""
import copy
import hashlib
import json
import re
import sqlite3
import sys
import threading
import time

from api_budget import Conflict, GenerationBudget
from api_notifications import Outbox, Receiver

DAY = 24 * 60 * 60


class ApiOps:
    def __init__(self, root, *, webhook_url=None, webhook_secret=None, max_spend_cents=0):
        self.budget = GenerationBudget(root, max_spend_cents)
        self._changed = threading.Condition()
        self._pending = {}
        self._accepted = {}
        self._delivery_errors = set()
        self.outbox = None
        if webhook_url is not None:
            self.outbox = Outbox(root, Receiver(webhook_url, webhook_secret))
            self.outbox.worker.start()

    def finished(self, job):
        if self.outbox:
            try:
                self.outbox.enqueue(job)
            except (OSError, sqlite3.Error, ValueError):
                self._delivery_errors.add(job["id"])
                print("Could not save video notification", file=sys.stderr)

    def describe(self, job):
        if not self.outbox:
            return dict(job)
        if job["id"] in self._delivery_errors:
            return dict(job, notification="failed", notificationAttempts=0)
        return self.outbox.describe(job)

    def close(self):
        if self.outbox:
            self.outbox.close()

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
