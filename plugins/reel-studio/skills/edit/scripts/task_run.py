"""Run a local project check, export marked captions, or render an MP4."""
import argparse
from collections import Counter
import json
from pathlib import Path

from captions import write_srt
from project import validate
from tracks import bus

FILES = {"analysis": "report.json", "captions": "captions.srt", "render": "export.mp4"}


def inspect(data):
    """Describe structural gaps and caption reading load on the render frame grid."""
    fps = data["fps"]
    clips = sorted(bus(data)["clips"], key=lambda c: (c["at"], c["track"]))
    gaps, cues, warnings = [], [], []
    covered = duration = last_cue = 0
    for clip in clips:
        start = round(clip["at"] * fps)
        end = start + round(clip["duration"] * fps)
        duration = max(duration, end)
        if clip["kind"] in ("video", "image") and (
                clip["opacity"] or any(k.get("opacity") for k in clip["keyframes"])):
            if start > covered:
                gaps.append([covered, start])
            covered = max(covered, end)
        if clip.get("caption"):
            text = clip["text"]
            cues.append((start, end, text))
            if start < last_cue:
                warnings.append(dict(id=clip["id"], frame=start, issue="overlap"))
            last_cue = max(last_cue, end)
            cps = len(" ".join(text.split())) * fps / (end - start)
            if cps > 20:
                warnings.append(dict(id=clip["id"], frame=start, issue="fast", charsPerSecond=round(cps, 1)))
    if duration > covered:
        gaps.append([covered, duration])
    report = dict(fps=fps, frames=duration, seconds=duration/fps, width=data["width"], height=data["height"],
                  clips=Counter(c["kind"] for c in clips), captions=len(cues), captionWarnings=warnings,
                  pictureGaps=gaps)
    return report, cues


def run(kind, project, root, output):
    if kind not in FILES:
        raise ValueError("Неизвестный тип задачи")
    if kind == "render":
        from timeline import render
        return render(project, root, output)
    data = validate(project, root)
    report, cues = inspect(data)
    if kind == "captions" and not cues:
        raise ValueError("Нет текстовых клипов с отметкой субтитров на видимых дорожках")
    output.mkdir(parents=True, mode=0o700)
    path = output/FILES[kind]
    if kind == "captions":
        write_srt(cues, path, data["fps"])
    else:
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=FILES)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        path = args.project.expanduser().resolve(strict=True)
        project = json.loads(path.read_text(encoding="utf-8"))
        print(run(args.kind, project, path.parent, args.out.expanduser()))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        parser.exit(1, str(error)+"\n")


if __name__ == "__main__":
    main()
