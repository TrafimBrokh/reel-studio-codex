"""Audit reserved generation costs for a local Video API session in USD cents."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path


MAX_CENTS = 1_000_000


class Conflict(ValueError):
    """The request conflicts with previously accepted work or the configured cap."""


def balance(limit, reserved):
    return dict(maxSpendCents=limit, reservedCents=reserved, remainingCents=limit - reserved)


def connect(path, mode):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Invalid budget ledger path")
    return sqlite3.connect(path.absolute().as_uri() + "?mode=" + mode, uri=True)


def summary(db):
    cap, total = db.execute("SELECT cap, reserved FROM budget").fetchone()
    return balance(cap, total)


class GenerationBudget:
    """Reserve a worst-case price once per named operation, before any provider call."""
    def __init__(self, root, max_spend_cents=0):
        if type(max_spend_cents) is not int or not 0 <= max_spend_cents <= MAX_CENTS:
            raise ValueError(f"Set a session cap from 0 to {MAX_CENTS} USD cents")
        self.path = Path(root) / "generation.sqlite" if max_spend_cents else None
        if self.path:
            with closing(connect(self.path, "rwc")) as db, db:
                db.execute("CREATE TABLE budget (cap INTEGER, reserved INTEGER CHECK(reserved BETWEEN 0 AND cap))")
                db.execute("INSERT INTO budget VALUES (?, 0)", (max_spend_cents,))
                db.execute("""CREATE TABLE reservations (
                    job TEXT, name TEXT, cents INTEGER CHECK(cents > 0),
                    PRIMARY KEY(job, name))""")

    def status(self):
        if not self.path:
            return balance(0, 0)
        with closing(connect(self.path, "ro")) as db:
            return summary(db)

    def reserve(self, job_id, data):
        if (not isinstance(data, dict) or set(data) != {"reservation", "cents"}
                or not isinstance(data["reservation"], str)
                or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", data["reservation"])
                or not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{32}", job_id)
                or type(data["cents"]) is not int or not 1 <= data["cents"] <= MAX_CENTS):
            raise ValueError("Expected a video ID, reservation key and positive integer USD cents")
        if not self.path:
            raise Conflict("Generation spending is disabled")
        name, cents = data["reservation"], data["cents"]
        with closing(connect(self.path, "rw")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT cents FROM reservations WHERE job=? AND name=?", (job_id, name)).fetchone()
            if row:
                if row[0] != cents:
                    raise Conflict("This reservation already has a different price")
            else:
                charged = db.execute("UPDATE budget SET reserved=reserved+? WHERE reserved+?<=cap", (cents, cents))
                if not charged.rowcount:
                    raise Conflict("Generation budget exceeded")
                db.execute("INSERT INTO reservations VALUES (?, ?, ?)", (job_id, name, cents))
            return dict(summary(db), id=job_id, reservation=name, cents=cents, created=row is None)

    def run(self, job_id, data, generate):
        """For trusted provider adapters that can enforce a hard per-operation price."""
        receipt = self.reserve(job_id, data)
        if not receipt["created"]:
            raise Conflict("Already reserved. Check the original operation before continuing")
        # A timeout can follow a successful purchase. Never automatically refund or retry it.
        return generate(max_cents=receipt["cents"])


def audit(root):
    with closing(connect(Path(root) / "generation.sqlite", "ro")) as db, db:
        db.execute("BEGIN")
        totals = dict(db.execute("SELECT job, SUM(cents) FROM reservations GROUP BY job"))
        result = summary(db)
        if sum(totals.values()) != result["reservedCents"]:
            raise ValueError("Inconsistent generation ledger")
        return dict(result, jobs=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="A private session started with a positive cap")
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.session), indent=2))
    except (OSError, sqlite3.Error, ValueError, TypeError) as error:
        parser.error(str(error))
