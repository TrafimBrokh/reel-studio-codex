"""Resume pending Video API webhooks from a private session directory."""
import argparse
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import socket
import sqlite3
import ssl
import sys
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit


ATTEMPTS = 12


def public(address):
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local:
        return False
    if ip.version == 4:
        # Some system Python releases classify special-purpose addresses as global.
        return not any(ip in ipaddress.ip_network(block) for block in
                       ("192.0.0.0/24", "192.88.99.0/24", "198.18.0.0/15"))
    return (ip in ipaddress.ip_network("2000::/3") and
            not any(ip in ipaddress.ip_network(block) for block in
                    ("2001::/23", "2002::/16", "3fff::/20")))


def event(job):
    if (job["state"] not in ("done", "error") or job["format"] not in ("mp4", "webm")
            or not re.fullmatch(r"[a-f0-9]{32}", job["id"])):
        raise ValueError("Expected a finished video job")
    return {"event": "video." + job["state"], "id": job["id"], "format": job["format"]}


class Receiver:
    def __init__(self, url, secret):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", secret or ""):
            raise ValueError("Set a separate random REEL_WEBHOOK_SECRET")
        if (not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[!-~]*)?", url or "")
                or any(c in url for c in "?#\\")):
            raise ValueError("Use a direct public HTTPS endpoint without credentials or query")
        parsed = urlsplit(url)
        host = parsed.hostname.rstrip(".")
        if (parsed.port == 0 or "." not in host or
                host.endswith((".localhost", ".local", ".internal"))):
            raise ValueError("Expected a public HTTPS receiver")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            if not public(ip):
                raise ValueError("Expected a public HTTPS receiver")
        self.target = hashlib.sha256(url.encode()).hexdigest()
        self.host = host
        self.port = parsed.port or 443
        self.path = parsed.path or "/"
        self.key = secret.encode("ascii")

    def send(self, job):
        body = json.dumps(event(job), separators=(",", ":")).encode()
        # Validate all answers on every attempt. Connect to the checked sockaddr
        # directly and verify the original DNS name during the TLS handshake.
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        if not addresses or any(not public(addr[4][0]) for addr in addresses):
            raise ValueError("Webhook receiver must resolve only to public addresses")
        family, kind, proto, _, address = addresses[0]
        context = ssl.create_default_context()
        client = http.client.HTTPSConnection(self.host, self.port, timeout=5, context=context)
        client.auto_open = False
        with closing(client), socket.socket(family, kind, proto) as sock:
            sock.settimeout(5)
            sock.connect(address)
            client.sock = context.wrap_socket(sock, server_hostname=self.host)
            stamp = str(int(time.time()))
            signature = hmac.digest(self.key, stamp.encode() + b"." + body, "sha256").hex()
            headers = {"Content-Type": "application/json", "X-Reel-Timestamp": stamp,
                       "X-Reel-Signature": "sha256=" + signature}
            client.request("POST", self.path, body, headers)
            with client.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError("Webhook was not acknowledged")


class Outbox:
    """Persist only event fields and delivery state. Reserve attempts before sending."""
    def __init__(self, root, receiver, *, resume=False):
        self.receiver = receiver
        self.path = Path(root) / "notifications.sqlite"
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self.run, name="video-webhooks", daemon=True)
        if self.path.is_symlink() or self.path.parent.is_symlink() or (resume and not self.path.is_file()):
            raise ValueError("Expected a private Video API session directory")
        with closing(self.connect()) as db, db:
            if not resume:
                db.execute("CREATE TABLE destination (digest TEXT NOT NULL)")
                db.execute("INSERT INTO destination VALUES (?)", (receiver.target,))
                db.execute("""CREATE TABLE deliveries (
                    id TEXT PRIMARY KEY, format TEXT, state TEXT,
                    status TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0, due REAL)""")
            if db.execute("SELECT digest FROM destination").fetchone() != (receiver.target,):
                raise ValueError("Use the original webhook endpoint")

    def connect(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError("Invalid outbox path")
        return sqlite3.connect(str(self.path))

    def enqueue(self, job):
        event(job)
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO deliveries(id, format, state, due) VALUES (?, ?, ?, ?)",
                       (job["id"], job["format"], job["state"], time.time()))
        self.wake.set()

    def describe(self, job):
        with closing(self.connect()) as db:
            result = db.execute("SELECT status, attempts FROM deliveries WHERE id=?", (job["id"],)).fetchone()
        status, attempts = result or ("pending", 0)
        return dict(job, notification=status, notificationAttempts=attempts)

    def step(self):
        """Try one due delivery. Return seconds until the next check or None when idle."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            db.execute("UPDATE deliveries SET status='failed' WHERE status='pending' AND attempts>=? AND due<=?",
                       (ATTEMPTS, now))
            row = db.execute("""SELECT id, format, state, attempts, due FROM deliveries
                                WHERE status='pending' ORDER BY due LIMIT 1""").fetchone()
            if not row:
                return None
            key, fmt, state, attempts, due = row
            if due > now:
                return due - now
            attempts += 1
            # A process killed during a POST leaves a recoverable one-minute lease.
            db.execute("UPDATE deliveries SET attempts=?, due=? WHERE id=?", (attempts, now + 60, key))

        try:
            self.receiver.send(dict(id=key, format=fmt, state=state))
        except Exception:
            status = "failed" if attempts == ATTEMPTS else "pending"
        else:
            status = "sent"
        due = time.time() + min(3600, 5 * 2 ** (attempts - 1))
        with closing(self.connect()) as db, db:
            db.execute("UPDATE deliveries SET status=?, due=? WHERE id=? AND attempts=?",
                       (status, due, key, attempts))
        return 0

    def run(self, drain=False):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                delay = self.step()
            except (OSError, sqlite3.Error, ValueError):
                if drain:
                    raise
                print("Video notification queue unavailable", file=sys.stderr)
                delay = 30
            if delay is None and drain:
                break
            self.wake.wait(delay)

    def close(self):
        self.stop.set()
        self.wake.set()
        self.worker.join(timeout=6)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--webhook", required=True, help="Original approved public HTTPS receiver")
    parser.add_argument("--resume", required=True, action="store_true", help="Send pending events")
    args = parser.parse_args()
    secret = os.environ.pop("REEL_WEBHOOK_SECRET", "")
    if secret == os.environ.get("REEL_API_TOKEN"):
        parser.error("Use a separate webhook signing secret")
    try:
        box = Outbox(args.session, Receiver(args.webhook, secret), resume=True)
        box.run(drain=True)
        with closing(box.connect()) as db:
            counts = dict(db.execute("SELECT status, count(*) FROM deliveries GROUP BY status"))
        print(json.dumps(counts))
        if counts.get("failed"):
            sys.exit(1)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
