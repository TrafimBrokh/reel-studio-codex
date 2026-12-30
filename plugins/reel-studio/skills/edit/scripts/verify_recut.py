"""Apply one explicitly approved recut, render a new file and verify measurable changes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import film_review
import project
import recut_plan
import review_loop
import timeline
import verify_recut_bounds


def _digest(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _history(previous, token):
    """Validate the entire chain before creating files or touching the renderer."""
    review_loop._prior_issues(previous)
    review_loop._cut(previous.get("cut"))
    verdict = previous.get("verdict")
    blocked = [fix.get("blocking") for fix in previous["fixes"]]
    if (verdict not in ("ready", "recut", "incomplete")
            or any(type(flag) is not bool for flag in blocked)
            or (verdict == "recut") != any(blocked)):
        raise ValueError("The previous verdict and its blocking findings disagree")
    prior = review_loop._plans(previous["verificationHistory"]) if "verificationHistory" in previous else []
    return review_loop._plans(prior + [token])


def _observations(verdict):
    # Retain source and timing, never import private reviewer prose into evidence.
    result = {}
    for finding in verdict["fixes"]:
        start, end = finding.get("start"), finding.get("end")
        if start is not None or end is not None:
            project.number(start, 0, 86400, "finding start")
            project.number(end, start, 86400, "finding end")
        result[finding["id"]] = dict(start=start, end=end)
    return result


def _issues(previous, current, plan, evidence):
    prior, latest = _observations(previous), _observations(current)
    changes = current["changes"]
    targeted = {item["fix"] for item in plan["edits"]}
    results = []
    for status in ("reopened", "new", "open", "unconfirmed", "verified"):
        for key in changes[status]:
            results.append(dict(id=key, status="needs_review" if status == "unconfirmed" else status,
                                targeted=key in targeted, before=prior.get(key), after=latest.get(key),
                                evidence=evidence.get(key)))
    return results


def _sheet(result):
    lines = ["# Check the revised cut", "",
             "[Watch the export](export/export.mp4) · [Review](review/review.html) · [Findings](verdict.md)",
             "", f"Pass {result['pass']} · {result['samples']} sampled frames · plan `{result['plan']}`", "",
             "Check every change in playback. A verified measurement covers only the stated defect.",
             "Missing observations and semantic fixes still need human review.", ""]
    for row in result["issues"]:
        stamp = row["after"] or row["before"]
        time = "Untimed" if not stamp or stamp["start"] is None else f"{stamp['start']:.3f}–{stamp['end']:.3f} s"
        target = " · planned" if row["targeted"] else ""
        lines.append(f"- {row['status']} · `{row['id']}` · {time}{target}")
        if row["evidence"]:
            lines.append("  " + review_loop._literal(json.dumps(row["evidence"], allow_nan=False)))
    return "\n".join(lines) + "\n"


def verify(args):
    previous = review_loop.load_json(args.verdict)
    plan = review_loop.load_json(args.plan)
    history = _history(previous, args.approved_plan)
    _observations(previous)
    destination = args.out.expanduser()
    if destination.name in ("", ".."):
        raise ValueError("Choose a fresh named folder")
    destination = destination.parent.resolve() / destination.name
    applied = recut_plan.apply_plan(args.project, previous, plan, args.approved_plan, destination)
    path = Path(applied["project"])
    out = path.parent
    source = args.project.expanduser().resolve(strict=True)
    original = review_loop.load_json(source)
    if recut_plan._digest([str(source), original]) != plan["project"]:
        raise ValueError("Project changed during verification")
    before = project.validate(original, source.parent)
    raw = review_loop.load_json(path)
    after = project.validate(raw, out)
    movie = timeline.render(raw, out, out / "export")
    digest = _digest(movie)
    report = film_review.review(movie, out / "review", project=path, faces=False,
                                frames=True, opening=True)
    measured = verify_recut_bounds.measure(before, after, plan, report, previous)
    if any(f.get("code") == "visual_gap" for f in previous["fixes"]):
        import verify_recut_gap
        measured.update(verify_recut_gap.measure(before, after, plan, report, previous, movie=movie))
    evidence = dict(measured)
    if args.before_video:
        import verify_recut_audio
        audio = verify_recut_audio.measure(args.before_video, movie, plan, previous, before, after)
        for key, levels in audio.items():
            evidence.setdefault(key, levels)

    # Never issue a verification for a file replaced between rendering and review.
    if (digest != _digest(movie) or recut_plan._media(after) != plan["media"]
            or recut_plan._digest(review_loop.load_json(path)) != recut_plan._digest(raw)
            or recut_plan._digest(review_loop.load_json(out / "review/review.json")) != recut_plan._digest(report)):
        raise ValueError("Revised project, media or export changed during review")
    current = review_loop.record(report, out, previous=previous, verified=sorted(measured),
                                 verification_history=history)
    result = dict(schemaVersion=1, status="needs_review", plan=args.approved_plan,
                  exportSha256=digest, samples=report["quality"]["samples"],
                  issues=_issues(previous, current, plan, evidence))
    result["pass"] = len(history)
    review_loop.write_json(out / "verification.json", result)
    with (out / "verification.md").open("x", encoding="utf-8") as file:
        file.write(_sheet(result))
    return dict(status=result["status"], project=str(path), video=str(movie), verdict=str(out / "verdict.json"),
                verification=str(out / "verification.json"), sheet=str(out / "verification.md"))


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("project", type=Path, help="Original trusted v2 project")
    parser.add_argument("verdict", type=Path, help="Matching verdict.json")
    parser.add_argument("plan", type=Path, help="Reviewed plan.json from recut_plan.py preview")
    parser.add_argument("--approved-plan", required=True, help="Exact plan ID after creator approval")
    parser.add_argument("--before-video", type=Path, help="Original full export for volume comparisons")
    parser.add_argument("-o", "--out", type=Path, required=True, help="Fresh private destination")
    return verify(parser.parse_args(argv))


if __name__ == "__main__":
    try:
        print(json.dumps(cli(), ensure_ascii=False))
    except OSError:
        raise SystemExit("Verification failed. Check local inputs and choose a fresh output directory.")
    except (ValueError, TypeError, RuntimeError, ArithmeticError, KeyError, IndexError,
            AttributeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Verification failed: {error}")
