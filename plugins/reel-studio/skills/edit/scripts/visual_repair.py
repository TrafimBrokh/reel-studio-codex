"""Make a separate editable copy, repair conservative visual defects and check a new export."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import subprocess
import tempfile

import brief_report
import project as schema
import timeline
from tracks import bus
import visual_qa


TITLES = {"title_unsafe", "title_clipped", "title_collision", "face_title"}
SAFE = visual_qa.SAFE


def _save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2)+"\n", encoding="utf-8")


def _relink(project, root, destination):
    # Rebase only known project links. No arbitrary metadata paths are opened or copied.
    def relink(row, key):
        if isinstance(row, dict) and isinstance(row.get(key), str) and row[key]:
            row[key] = os.path.relpath(root/row[key], destination)

    for clip in project["clips"]:
        if clip["kind"] != "text":
            relink(clip, "path")
        for field in ("audioFx", "speedCurve"):
            for name in ("source", "original", "rendered"):
                relink(clip.get(field), name)
    for link in project.get("referenceLinks", []):
        relink(link, "path")


def _inside(box, limit):
    return (limit[0] <= box[0] < box[2] <= limit[2] and
            limit[1] <= box[1] < box[3] <= limit[3])


def _overlap(box, other, pad=0):
    return (box[0] < other[2]+pad and box[2] > other[0]-pad and
            box[1] < other[3]+pad and box[3] > other[1]-pad)


def _concurrent(a, b):
    return a["at"] < b["at"]+b["duration"]-1e-8 and b["at"] < a["at"]+a["duration"]-1e-8


def _placement(clip, issues, titles, bounds, width, height):
    """Choose the nearest safe anchor, preferring the original size."""
    if (clip["opacity"] != 1 or clip["keyframes"] or clip.get("maskPath") or
            clip["mask"] != "none" or clip["rotation"] or clip["id"].startswith("motion-")):
        return None
    blocked = []
    collision = False
    current = bounds[clip["id"]]
    if not current:
        return None
    for other in titles:
        if other is clip or not _concurrent(clip, other):
            continue
        box = bounds[other["id"]]
        if not box or other["keyframes"] or len(blocked) >= 32:
            return None
        blocked.append(box)
        collision |= _overlap(current, box)
    face = next((i for i in issues if i["code"] == "face_title"), None)
    if not face and _inside(current, SAFE) and not collision:
        return None
    x, y = clip["x"], clip["y"]
    if face:
        evidence = face.get("evidence", {})
        y = evidence.get("suggestedY")
        faces = evidence.get("faceBoxes")
        if type(y) not in (int, float) or not SAFE[1] < y < SAFE[3] or not faces or len(faces) > 64:
            return None
        for rect in faces:
            if (len(rect) != 4 or any(type(v) not in (int, float) for v in rect) or
                    not _inside(rect, (0, 0, 1, 1))):
                return None
            blocked.append(rect)
        if not any(_overlap(current, rect) for rect in faces):
            return None

    for factor in ([1] if face else [1, .9, .8, .7, .6]):
        scale = clip["scale"]*factor
        if scale < .05 or factor < 1 and scale*clip["fontSize"] < max(10, .018*min(width, height)):
            break
        left, top, right, bottom = [(v-center)*factor for v, center in
                                    zip(current, (clip["x"], clip["y"])*2)]
        xmin, xmax = SAFE[0]+1/width-left, SAFE[2]-1/width-right
        ymin, ymax = SAFE[1]+1/height-top, SAFE[3]-1/height-bottom
        if xmin > xmax or ymin > ymax:
            continue
        xs, ys = {x}, {y}
        if not face:
            xs = {max(xmin, min(xmax, x))}
            ys = {max(ymin, min(ymax, y))}
            for a, b, c, d in blocked:
                xs.update([a-right-.021, c-left+.021])
                ys.update([b-bottom-.021, d-top+.021])
        choices = []
        for cx in xs:
            for cy in ys:
                if not xmin <= cx <= xmax or not ymin <= cy <= ymax:
                    continue
                candidate = cx+left, cy+top, cx+right, cy+bottom
                if any(_overlap(candidate, b, .02) for b in blocked):
                    continue
                choices.append((((cx-x)*width)**2 + ((cy-y)*height)**2, cx, cy))
        if choices:
            _, cx, cy = min(choices)
            return {k: v for k, v in dict(x=cx, y=cy, scale=scale).items() if v != clip[k]}
    return None


def _gap(visible, markers, issue, fps, locked, original):
    """Only extend one plain shot. Never ripple edits, mix new audio or invent frames."""
    start, end = [round(issue[k]*fps) for k in ("start", "end")]
    n = end-start
    if not 1 <= n <= min(3, fps//10) or any(start <= round(m["at"]*fps) <= end for m in markers):
        return None
    left, right = [], []
    for c in visible:
        a, b = round(c["at"]*fps), round((c["at"]+c["duration"])*fps)
        if a < end and b > start:
            return None
        if c["kind"] == "text":
            continue
        if b == start:
            left.append(c)
        if a == end:
            right.append(c)
    if len(left) != 1 or len(right) != 1 or left[0]["track"] != right[0]["track"]:
        return None
    for c in (left[0], right[0]):
        if (c["kind"] not in ("image", "video") or c["track"] in locked or
                c["mask"] != "none" or c.get("maskPath") or c["opacity"] != 1 or
                c["keyframes"] or c["fadeIn"] or c["fadeOut"] or c["speed"] != 1 or
                c["rotation"] or c["x"] != .5 or c["y"] != .5 or c["scale"] != 1 or
                any(original[c["id"]].get(k) for k in ("speedCurve", "audioFx", "locked"))):
            return None
    a, b = left[0], right[0]
    if a["kind"] == "video" and a["path"] == b["path"]:
        available = b["offset"] - (a["offset"] + a["duration"])
        if -1e-8 <= available < n/fps-1e-8:
            return None
    for c in (a, b):
        info = schema.media_info(Path(c["path"]))
        if info["alpha"] or (info["audio"] and c["volume"]):
            continue
        update = {"duration": (round(c["duration"]*fps)+n)/fps}
        if c is left[0]:
            if c["kind"] == "video" and c["offset"]+update["duration"] > info["duration"]+1e-8:
                continue
        else:
            update["at"] = start/fps
            if c["kind"] == "video":
                if c["offset"] < n/fps:
                    continue
                update["offset"] = c["offset"]-n/fps
        return c, update
    return None


def _apply(raw, checked, issues, locked):
    """Update the original schema, retaining user keys dropped by normalisation."""
    locked = set(locked) | {int(n) for n in raw.get("lockedTracks", [])}
    locked.update(int(n) for n, settings in raw.get("trackSettings", {}).items() if settings.get("locked"))
    visible = [c for c in bus(checked)["clips"] if c["kind"] != "audio" and
               (c["opacity"] or any(k.get("opacity") for k in c["keyframes"]))]
    original = {c["id"]: c for c in raw["clips"]}
    titles = [c for c in visible if c["kind"] == "text"]
    groups = defaultdict(list)
    changes, skipped = [], []

    def change(c, fields, code, message, start=None):
        changes.append(dict(code=code, clipId=c["id"], start=c["at"] if start is None else start,
                            message=message,
                            before={k: c[k] for k in fields}, updated=fields))
        c.update(fields)
        original[c["id"]].update(fields)

    for issue in issues:
        if issue["code"] in TITLES and issue.get("clipId") in original:
            groups[issue["clipId"]].append(issue)
        elif issue["code"] == "visual_gap":
            proposal = _gap(visible, checked.get("markers", []), issue, checked["fps"], locked, original)
            if proposal:
                change(*proposal, "visual_gap", "Закрыл короткий разрыв, продлив соседний план без изменения звука.",
                       start=issue["start"])
            else:
                skipped.append(dict(code="visual_gap", start=issue["start"],
                                    message="Проверьте разрыв вручную. Безопасного продолжения кадра нет."))

    if groups:
        size = checked["width"], checked["height"]
        bounds = {c["id"]: visual_qa.title_bounds(c, *size) for c in titles}
        for c in titles:
            cid = c["id"]
            if cid not in groups:
                continue
            group = groups[cid]
            code = "face_title" if any(i["code"] == "face_title" for i in group) else group[0]["code"]
            proposal = None
            if c["track"] not in locked and not original[cid].get("locked"):
                proposal = _placement(c, group, titles, bounds, *size)
            if proposal:
                change(c, proposal, code, "Сместил титр от лица." if code == "face_title" else
                       "Разместил титр в безопасной области без пересечения с другими титрами.")
                bounds[cid] = visual_qa.title_bounds(c, *size)
            else:
                skipped.append(dict(code=code, clipId=cid, start=c["at"],
                                    message="Титр оставлен на месте. Проверьте анимацию, блокировку и отступы."))
    return changes, skipped


def _repair(video, project, dest, report, locked, faces):
    raw, root = brief_report._load(project)
    data = schema.validate(raw, root)
    info = brief_report._probe(video)
    fps = data["fps"]
    seconds = timeline.export_window(data)[1]/fps
    if (info["size"] != [data["width"], data["height"]] or
            abs((info["fps"] or 0)-fps) > .05 or abs(info["seconds"]-seconds) > 1/fps+.001):
        raise ValueError("Use the full export at the original project size and frame rate")
    if report is None:
        report = visual_qa.analyze(video, project, out=dest/"before")
    issues = list(report["issues"])
    if faces:
        import face_review
        issues.extend(face_review.analyze(video, project)["issues"])
    changes, skipped = _apply(raw, data, issues, locked)
    _relink(raw, root, dest)
    schema.validate(raw, dest)
    project_path = dest/"project.json"
    _save(project_path, raw)
    result = dict(project="project.json", changes=changes, skipped=skipped, video=None,
                  beforeCount=len(issues), after=None, afterFaces=None, status="unchanged")
    if changes:
        output = timeline.render(raw, dest, dest/"export")
        after = visual_qa.analyze(output, project_path, out=dest/"after")
        result.update(video=str(output.relative_to(dest)), after=after)
        remaining = list(after["issues"])
        if any(i["code"] == "face_title" for i in issues):
            import face_review
            result["afterFaces"] = face_review.analyze(output, project_path)
            remaining.extend(result["afterFaces"]["issues"])
        result["status"] = "review" if remaining or skipped else "clear"
    _save(dest/"repair.json", result)
    return result


def repair(video, project, out, *, report=None, locked=(), faces=False):
    """Use a full original export and its trusted project. Never replace an existing directory."""
    target = Path(out).expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError("Choose a fresh repair folder")
    target.parent.mkdir(parents=True, exist_ok=True)
    # A sibling stage keeps relative paths identical after publishing a successful pass.
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        dest = Path(temp).resolve()
        try:
            result = _repair(video, project, dest, report, locked, faces)
        except (KeyError, TypeError, IndexError, AttributeError, StopIteration, ArithmeticError,
                subprocess.SubprocessError) as exc:
            raise ValueError("Check the original video, timeline and analysis report") from exc
        target.mkdir(mode=0o700)
        for file in dest.iterdir():
            file.rename(target/file.name)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("project", type=Path)
    parser.add_argument("-o", "--out", required=True, type=Path)
    parser.add_argument("--faces", action="store_true", help="Also check title placement against Apple Vision face boxes")
    parser.add_argument("--lock", type=int, action="append", default=[], choices=range(32), metavar="TRACK",
                        help="Protect a zero-based track number. Repeat as needed")
    args = parser.parse_args()
    try:
        result = repair(args.video, args.project, args.out, locked=args.lock, faces=args.faces)
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
