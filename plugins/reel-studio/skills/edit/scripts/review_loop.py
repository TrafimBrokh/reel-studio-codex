"""Turn a local film review into a private, ordered checklist across revisions."""
import argparse
import json
from pathlib import Path
import re
import unicodedata

import review_rubric


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON fields")
    return data


def load_json(path, kind=dict):
    path = Path(path).expanduser()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024**2:
        raise ValueError("Choose a regular local JSON file up to 32 MiB")
    try:
        data = json.loads(path.read_bytes(), object_pairs_hook=_unique)
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError, OverflowError) as error:
        raise ValueError("Check JSON encoding, finite numbers and distinct fields") from error
    if not isinstance(data, kind):
        raise ValueError(f"Expected a JSON {kind.__name__}")
    return data


def write_json(path, data):
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
    with path.open("x", encoding="utf-8") as file:
        file.write(text + "\n")


def fresh(path):
    out = Path(path).expanduser()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    return out.resolve(strict=True)


def _identifiers(values):
    if (not isinstance(values, (tuple, list))
            or any(not isinstance(x, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,63}", x) for x in values)
            or len(set(values)) != len(values)):
        raise ValueError("Expected distinct issue IDs from the local verdict")
    return set(values)


def issue_ids(data):
    if (not isinstance(data, dict) or type(data.get("schemaVersion")) is not int
            or data["schemaVersion"] != 1 or not isinstance(data.get("fixes"), list)
            or any(not isinstance(row, dict) or "id" not in row for row in data["fixes"])):
        raise ValueError("Use a supported review_loop verdict")
    return _identifiers([item["id"] for item in data["fixes"]])


def _cut(value):
    if value is not None and (not isinstance(value, str) or not re.fullmatch("[a-zA-Z0-9_-]{1,128}", value)):
        raise ValueError("Use a short cut ID")
    return value


def _previous(data, previous):
    if previous is None or isinstance(previous, dict):
        return previous
    folder = Path(previous).expanduser()
    path = folder / "verdict.json"
    if path.exists() or path.is_symlink():
        return load_json(path)
    if (data["cut"] and (folder / "delivery.json").is_file()
            and load_json(folder / "delivery.json").get("cut") == data["cut"]):
        data["warnings"].append("Previous delivery has no issue history.")
        return None
    raise ValueError("Choose a previous folder with verdict.json")


def _plans(values):
    if (not isinstance(values, list) or not 1 <= len(values) <= 5
            or any(not isinstance(v, str) or not re.fullmatch("[0-9a-f]{20}", v) for v in values)
            or len(set(values)) != len(values)):
        raise ValueError("Use one to five distinct verification plan IDs")
    return list(values)


def _prior_issues(old):
    active = issue_ids(old)
    changes = old.get("changes")
    if not isinstance(changes, dict) or "unconfirmed" not in changes:
        raise ValueError("Missing previous issue history")
    pending = _identifiers(changes["unconfirmed"])
    human = _identifiers(changes.get("resolved", []))
    measured = _identifiers(changes.get("verified", []))
    # Older verdicts only recorded resolutions from their most recent pass.
    closed = _identifiers(changes["closed"]) if "closed" in changes else human | measured
    if (active & pending or (active | pending) & closed or human & measured
            or (human | measured) - closed):
        raise ValueError("Inconsistent prior issue history")
    seen = set()
    for key in ("new", "open", "reopened"):
        ids = _identifiers(changes.get(key, []))
        if ids & seen or ids - active:
            raise ValueError("Inconsistent prior findings")
        seen.update(ids)
    return active | pending, closed


def _changes(data, previous, resolved, verified=(), verification_history=None):
    current = issue_ids(data)
    prior, closed, history = set(), set(), []
    old = _previous(data, previous)
    if old is not None:
        prior, closed = _prior_issues(old)
        cut = _cut(old.get("cut"))
        data["cut"] = data["cut"] or cut
        if cut is not None and cut != data["cut"]:
            raise ValueError("Use a previous verdict from the same cut")
        if "verificationHistory" in old:
            history = _plans(old["verificationHistory"])
    if verification_history is not None:
        plans = _plans(verification_history)
        if plans[:len(history)] != history:
            raise ValueError("Keep all previous verification plans in order")
        history = plans
    if history:
        data["verificationHistory"] = history

    confirmed, measured = _identifiers(resolved), _identifiers(verified)
    if confirmed & measured:
        raise ValueError("Keep human and measured resolutions separate")
    if (confirmed | measured) - (prior - current):
        raise ValueError("Only confirm prior issues that are absent from this review")
    if measured and measured - {f["id"] for f in old["fixes"] if f.get("source") == "quality"}:
        raise ValueError("Only active technical findings can receive measured verification")
    # A missing detector, moved timestamp or changed note is not proof of a fix.
    pending = prior - current - confirmed - measured
    if pending and data["verdict"] == "ready":
        data["verdict"] = "incomplete"
    return dict(new=sorted(current - prior - closed), open=sorted(current & prior),
                reopened=sorted(current & closed), unconfirmed=sorted(pending),
                resolved=sorted(confirmed), verified=sorted(measured),
                closed=sorted((closed - current) | confirmed | measured))


def _literal(value):
    # Keep arbitrary reviewer text inside a code span, even with embedded backticks.
    plain = "".join(" " if unicodedata.category(c).startswith("C") else c for c in value)
    fence = "`" * (1 + max((len(s) for s in re.findall("`+", plain)), default=0))
    return f"{fence} {plain} {fence}"


def _markdown(data):
    lines = ["# Review · " + data["verdict"], "",
             "Editorial assessment only. Verify the export, rights and delivery separately.", ""]
    if data["priority"]:
        first = data["priority"]
        label = "First blocker" if first["blocking"] else "First suggestion to verify"
        lines += [f"**{label}** · `{first['id']}` · {_literal(first['issue'])}", ""]
    lines += ["## Playback checks", ""]
    for key in ("checks", "rules"):
        for name, result in data.get(key, {}).items():
            lines.append(f"- {name} · {result}")
    lines += ["", "## Ordered fixes", ""]
    if not data["fixes"]:
        lines.append("No specific issue was reported.")
    for i, fix in enumerate(data["fixes"], 1):
        start, end = fix["start"], fix["end"]
        stamp = "Untimed" if start is None else f"{start:.3f}–{end:.3f} s"
        status = "blocking" if fix["blocking"] else "advisory"
        lines += [f"{i}. {stamp} · {status} · {fix['priority']} · {fix['source']} · `{fix['id']}`",
                  f"   {_literal(fix['issue'])} → {_literal(fix['action'])}", ""]
    lines += ["", "## Revision history", ""]
    if data["changes"]["resolved"] or data["changes"]["verified"]:
        lines += ["Resolved findings have human confirmation. Verified findings have measured evidence.", ""]
    for state, ids in data["changes"].items():
        lines.append(f"- {state} · " + (", ".join(ids) or "—"))
    if "verificationHistory" in data:
        lines += ["", "Verification plans in order · " + " → ".join(data["verificationHistory"])]
    if data["warnings"]:
        lines += ["", "## Review limits", ""] + ["- " + _literal(w) for w in data["warnings"]]
    return "\n".join(lines) + "\n"


def record(report, out, *, manual=None, previous=None, cut=None, resolved=(), verified=(),
           verification_history=None):
    """Record human resolutions separately from IDs proven by the recut verifier."""
    data = review_rubric.synthesize(report, manual)
    data["cut"] = _cut(cut)
    data["export"] = {k: report["quality"].get(k) for k in ("width", "height", "fps")}
    data["changes"] = _changes(data, previous, resolved, verified, verification_history)
    body = _markdown(data)
    out = Path(out)
    for path in (out / "verdict.md", out / "verdict.json"):
        if path.exists() or path.is_symlink():
            raise FileExistsError("Choose a fresh verdict destination")
    write_json(out / "verdict.json", data)
    with (out / "verdict.md").open("x", encoding="utf-8") as file:
        file.write(body)
    return data


def template(channel=None, library=None):
    form = dict(checks=dict.fromkeys(review_rubric.CHECKS, "unknown"), notes=[])
    if channel is not None:
        from director_memory import checklist
        view = checklist(channel, library, stages=("review",))
        form["rules"] = {item["id"]: "unknown" for item in view["stages"]["review"]}
    elif library is not None:
        raise ValueError("Choose a channel when using director memory")
    return form


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    form = actions.add_parser("template", allow_abbrev=False, help="Prepare manual playback checks")
    form.add_argument("--channel", help="Include approved local review rule IDs only")
    form.add_argument("--library", type=Path)
    review = actions.add_parser("review", allow_abbrev=False, help="Assess one rendered revision")
    review.add_argument("report", type=Path, help="review.json from film_review.py")
    review.add_argument("--manual", type=Path, help="Local playback assessment JSON")
    review.add_argument("--previous", type=Path, help="Previous verdict folder for this film")
    review.add_argument("--resolved", action="append", default=[], help="Confirmed prior issue ID. Repeat as needed")
    review.add_argument("--cut", help="Optional ID shared by deliveries of one cut")
    for action in (form, review):
        action.add_argument("--out", "-o", type=Path, required=True, help="New private folder")
    args = parser.parse_args(argv)
    if args.action == "template":
        data = template(args.channel, args.library)
        path = fresh(args.out) / "manual.json"
        write_json(path, data)
        return dict(manual=str(path))
    report = load_json(args.report)
    manual = load_json(args.manual) if args.manual else None
    out = fresh(args.out)
    try:
        data = record(report, out, manual=manual, previous=args.previous, cut=args.cut, resolved=args.resolved)
    except Exception:
        if not any(out.iterdir()):
            out.rmdir()
        raise
    return dict(verdict=data["verdict"], fixes=len(data["fixes"]),
                report=str(out / "verdict.json"), sheet=str(out / "verdict.md"))


if __name__ == "__main__":
    try:
        print(json.dumps(cli(), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, IndexError) as error:
        raise SystemExit(f"Review failed: {error}")
