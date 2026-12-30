"""Preview bounded numeric fixes. Apply an explicitly approved preview to a new timeline only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import project
import recut_ops
from review_loop import fresh, issue_ids, load_json, write_json
import timeline
from visual_repair import _relink


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _media(data):
    # Bind approval to the actual local sources. The plan stores only the digest.
    hashes = {}
    for path in sorted({c["path"] for c in data["clips"] if "path" in c}):
        digest = sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        hashes[path] = digest.hexdigest()
    return _digest(hashes)


def _check_export(data, verdict):
    info, fps = verdict["export"], data["fps"]
    seconds = timeline.export_window(data)[1] / fps
    if (info["width"] != data["width"] or info["height"] != data["height"]
            or abs(project.number(info["fps"], 1, 120, "review fps") - fps) > .05
            or abs(project.number(verdict["duration"], .001, 86400, "review duration") - seconds) > 1/fps + .001):
        raise ValueError("Review the full export at the original project size and frame rate")


def _propose(source, verdict, edits, scope, locks):
    if not isinstance(locks, list) or not isinstance(scope, list) or not 1 <= len(scope) <= 64:
        raise ValueError("Supply selected clips and optionally locked tracks")
    for track in locks:
        project.integer(track, 0, 31, "locked track")
    if len(set(locks)) != len(locks):
        raise ValueError("Supply each locked track once")
    known = issue_ids(verdict)
    if not isinstance(edits, list) or not 1 <= len(edits) <= 64:
        raise ValueError("Choose 1 to 64 numeric fixes")
    operations = []
    for item in edits:
        if (not isinstance(item, dict) or set(item) != {"fix", "op", "clip", "value"}
                or not isinstance(item["fix"], str) or item["fix"] not in known):
            raise ValueError("Each edit requires a current fix ID, op, clip and value")
        operations.append({k: item[k] for k in ("op", "clip", "value")})

    raw = load_json(source)
    source = source.expanduser().resolve(strict=True)
    revised = recut_ops.apply_operations(raw, operations, allowed_ids=scope)
    before = project.validate(raw, source.parent)
    _check_export(before, verdict)
    after = project.validate(revised, source.parent)
    # Preserve the resolved media even for paths like link/../clip.mp4. A lexical
    # relpath on the raw spelling could silently select a different local file.
    for raw_clip, checked in zip(revised["clips"], after["clips"]):
        if "path" in checked:
            raw_clip["path"] = checked["path"]
    clips = {c["id"]: c for c in before["clips"]}
    updated = {c["id"]: c for c in after["clips"]}
    findings = {f["id"]: f for f in verdict["fixes"]}
    changes = {}
    for item in edits:
        clip_id, op = item["clip"], item["op"]
        old, new = clips[clip_id], updated[clip_id]
        if old["track"] in locks:
            raise ValueError("Leave explicitly locked tracks unchanged")
        finding = findings[item["fix"]]
        start, end = finding["start"], finding["end"]
        if start is not None or end is not None:
            start = project.number(start, 0, 86400, "issue start")
            end = project.number(end, start, 86400, "issue end")
            if (start >= end or start >= old["at"] + old["duration"] - 1e-9
                    or end <= old["at"] + 1e-9):
                raise ValueError("Choose a clip that overlaps the finding")
        fields = ("at", "duration", "offset") if op.startswith("trim_") else (op,)
        delta = {key: [old[key], new[key]] for key in fields if old[key] != new[key]}
        if not delta:
            raise ValueError("Remove edits that leave the clip unchanged")
        row = changes.setdefault(clip_id, dict(clip=clip_id, track=old["track"], values={}))
        row["values"].update(delta)
    return dict(schemaVersion=1, project=_digest([str(source), raw]), media=_media(before),
                verdict=_digest(verdict), clips=scope, lockedTracks=locks,
                edits=edits, changes=list(changes.values())), revised


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    preview = actions.add_parser("preview", allow_abbrev=False, help="Check edits and print a plan ID")
    apply = actions.add_parser("apply", allow_abbrev=False, help="Apply a reviewed plan to a copy")
    for action in (preview, apply):
        action.add_argument("project", type=Path, help="Trusted local v2 project")
        action.add_argument("verdict", type=Path, help="verdict.json for the matching export")
        action.add_argument("--out", "-o", type=Path, required=True, help="New private folder")
    preview.add_argument("edits", type=Path, help="JSON array of fix, clip, op and numeric value")
    preview.add_argument("--clip", dest="clips", action="append", required=True, help="Allowed ID. Repeat as needed")
    preview.add_argument("--lock-track", action="append", default=[], type=int, help="Extra locked track")
    apply.add_argument("plan", type=Path, help="Reviewed plan.json")
    apply.add_argument("--approved-plan", required=True, help="Exact ID from preview after human approval")
    args = parser.parse_args(argv)
    verdict = load_json(args.verdict)
    if args.action == "preview":
        plan, _ = _propose(args.project, verdict, load_json(args.edits, list), args.clips, args.lock_track)
        path = fresh(args.out) / "plan.json"
        write_json(path, plan)
        return dict(status="awaiting_approval", plan=_digest(plan)[:20], preview=str(path))

    plan = load_json(args.plan)
    if args.approved_plan != _digest(plan)[:20]:
        raise ValueError("Use the exact reviewed plan ID")
    current, revised = _propose(args.project, verdict, plan["edits"], plan["clips"], plan["lockedTracks"])
    if _digest(plan) != _digest(current):
        raise ValueError("Project, media, review or plan changed. Preview a fresh proposal")
    root = args.project.expanduser().resolve(strict=True).parent
    target = fresh(args.out)
    try:
        # The destination must exist before resolving rebased ../media links strictly.
        _relink(revised, root, target)
        project.validate(revised, target)
    except Exception:
        target.rmdir()
        raise
    path = target / "project.json"
    write_json(path, revised)
    return dict(status="needs_render_and_review", project=str(path), plan=args.approved_plan)


if __name__ == "__main__":
    try:
        print(json.dumps(cli(), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError,
            ArithmeticError, IndexError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Recut failed: {error}")
