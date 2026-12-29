"""Run the render API with opt-in signed job notifications to one HTTPS receiver."""
import hmac
import http.client
import json
import os
import re
import sys
import time
from urllib.parse import urlsplit

import render_api


class Webhook:
    """One trusted operator-supplied URL per API session, independent of job input."""
    def __init__(self, url, secret):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", secret):
            raise ValueError("Set REEL_WEBHOOK_SECRET to a separate random URL-safe secret")
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[!-~]*)?", url):
            raise ValueError("Set REEL_WEBHOOK_URL to an approved HTTPS endpoint")
        target = urlsplit(url)
        if any(c in url for c in ("?", "#", "\\")) or target.port == 0:
            raise ValueError("Use a direct HTTPS endpoint without query or fragment")
        self.host = target.hostname
        self.port = target.port or 443
        self.path = target.path or "/"
        self.key = secret.encode("ascii")

    def __call__(self, job):
        # Exclude paths, titles, errors, project aliases and user content by construction.
        if (job["state"] not in ("done", "error") or job["format"] not in ("mp4", "webm")
                or not re.fullmatch(r"[0-9a-f]{32}", job["id"])):
            raise ValueError("Expected a finished render job")
        event = {"event": "render." + job["state"], "id": job["id"], "format": job["format"]}
        body = json.dumps(event, separators=(",", ":")).encode("utf-8")
        stamp = str(int(time.time()))
        signature = hmac.digest(self.key, stamp.encode("ascii") + b"." + body, "sha256").hex()
        headers = {"Content-Type": "application/json", "X-Reel-Timestamp": stamp,
                   "X-Reel-Signature": "sha256=" + signature}
        # A direct connection sends a single POST without following redirects.
        connection = http.client.HTTPSConnection(self.host, self.port, timeout=5)
        try:
            connection.request("POST", self.path, body, headers)
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError("Webhook receiver did not acknowledge the event")
        finally:
            connection.close()


def configured():
    key = os.environ.pop("REEL_WEBHOOK_SECRET", "")
    url = os.environ.pop("REEL_WEBHOOK_URL", "")
    if key and key == os.environ.get("REEL_API_TOKEN"):
        raise ValueError("Choose different secrets for webhook signatures and API access")
    return Webhook(url, key)


if __name__ == "__main__":
    if "-h" in sys.argv or "--help" in sys.argv:
        print(__doc__, "Set REEL_WEBHOOK_URL and REEL_WEBHOOK_SECRET to enable delivery.")
        render_api.main()
    else:
        try:
            callback = configured()
        except ValueError as exc:
            sys.exit(str(exc))
        render_api.main(notify=callback)
