"""Create a self-contained Wild North project with animated transitions and sound cues."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import make_demo

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"


def run(script, *args):
    subprocess.run([sys.executable, "-B", SCRIPTS / script, *args], check=True,
                   stdout=subprocess.DEVNULL)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build(folder):
    shots = folder / "shots"
    shots.mkdir()
    make_demo.build(shots)
    project = read(shots / "project.json")
    project.update(name="Wild North • 03", fps=25, markers=[])
    for clip in project["clips"]:
        if "path" in clip:
            clip["path"] = "shots/" + clip["path"]
        if clip["kind"] == "video":
            clip["at"] = {"Dawn": 0, "Summit": 3.4, "Dusk": 5.8}[clip["id"]]
        elif clip["kind"] == "audio":
            clip.update(duration=8.8, fadeOut=.72)
        else:
            # Leave the picture unobstructed during the two 0.6 s transitions.
            clip["track"] += 1
            index = int(clip["id"].split("-")[-1])
            clip["at"], clip["duration"] = [(0, 3.4), (4, 1.8), (6.4, 2.4)][index]
            clip["fadeIn"] = .2
            for key in clip.get("keyframes", []):
                key["t"] = clip["duration"]
    for first, second, style, start, label in [
        ("Dawn", "Summit", "zoom-in", 3.4, "Ascent"),
        ("Summit", "Dusk", "film-burn", 5.8, "Nightfall"),
    ]:
        dest = folder / style
        run("transitions.py", shots / (first + ".mp4"), shots / (second + ".mp4"),
            "--style", style, "--duration", "0.6", "--project", dest)
        layer = next(c for c in read(dest / "project.json")["clips"] if c["id"] == style)
        layer.update(at=start, path=style + "/" + layer["path"])
        project["clips"].append(layer)
        project["markers"].append(dict(at=start, label=label))
    write(folder / "cut.json", project)
    run("sfx.py", "make", "whoosh", "-o", folder / "sweep.wav", "--duration", "0.6",
        "--gain-db", "-17", "--seed", "42")
    result = folder / "project.json"
    run("sound_cue.py", folder / "cut.json", folder / "sweep.wav", "--marker", "Ascent",
        "--gain", "-3", "-o", result)
    project = read(result)
    tracks = [("Waves", "Sound"), ("Landscapes", "Film"), ("Transitions", "Film"),
              ("Chapter", "Type"), ("Location", "Type"), ("Sweep", "Sound")]
    project["trackSettings"] = {str(i): dict(name=name, group=group)
                                for i, (name, group) in enumerate(tracks)}
    write(result, project)
    run("timeline.py", "check", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    target = parser.parse_args().out.expanduser().absolute()
    if target.exists() or target.is_symlink():
        parser.error("Choose a new folder for the showcase")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "showcase"
        folder.mkdir()
        build(folder)
        folder.rename(target)
    print(target / "project.json")


if __name__ == "__main__":
    main()
