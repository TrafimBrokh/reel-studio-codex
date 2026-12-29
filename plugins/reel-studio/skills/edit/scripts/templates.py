"""List, save and fill editable Reel Studio templates using named media and text slots."""
import argparse
import copy
import json
import re
from pathlib import Path

from project import media_info, portable, validate

BUILTINS = Path(__file__).resolve().parents[1] / "assets" / "templates"


def load(path):
    return json.loads(path.expanduser().read_text(encoding="utf-8"))


def write(path, data):
    if path.suffix.lower() != ".json":
        raise ValueError("Choose a new .json filename")
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(payload + "\n")


def fields(entries):
    result = {}
    for pair in entries:
        name, sep, value = pair.partition("=")
        if not sep or not value.strip() or name in result:
            raise ValueError(f"Expected a unique NAME=VALUE pair for {name}")
        result[name] = value
    return result


def describe(template):
    if template.get("templateVersion") != 1 or template["project"]["version"] != 2:
        raise ValueError("Expected a Reel Studio template v1 with a v2 timeline")
    slots = {}
    for item in template["project"]["clips"]:
        key, kind = item["slot"], item["kind"]
        if not re.fullmatch(r"[\w-]{1,100}", key):
            raise ValueError("Use letters, numbers, underscores or dashes in slot names")
        if "path" in item or kind not in ("image", "video", "audio", "visual", "text"):
            raise ValueError("Template clips must use slots, without fixed media paths")
        entry = slots.setdefault(key, {"kind": kind, "clips": []})
        if entry["kind"] != kind:
            raise ValueError(f"Conflicting kinds for slot {key}")
        entry["clips"].append(item["id"])
        if kind == "text":
            entry["default"] = item["text"]
        elif kind != "image":
            end = item.get("offset", 0) + item["duration"] * item.get("speed", 1)
            entry["secondsIfTimed"] = max(entry.get("secondsIfTimed", 0), end)
    if not slots:
        raise ValueError("Empty template")
    return slots


def save_design(project, root, names):
    """Strip media paths. Shared sources keep a common binding across multiple cuts."""
    design = copy.deepcopy(project)
    sources = {}
    normalized = validate(design, root)
    for clip in normalized["clips"]:
        key = ("media", clip["path"]) if clip.get("path") else ("text", clip["id"])
        sources.setdefault(key, []).append(clip["id"])
    by_id = {clip["id"]: clip for clip in design["clips"]}
    if len(set(names.values())) != len(names) or not set(names.values()) <= set(by_id):
        raise ValueError("Each --slot must identify a distinct existing clip ID")
    overrides = {uid: name for name, uid in names.items()}
    for index, ids in enumerate(sources.values(), 1):
        chosen = [overrides[uid] for uid in ids if uid in overrides]
        if len(chosen) > 1:
            raise ValueError("Assign just one slot per shared media file")
        slot = chosen[0] if chosen else f"slot-{index}"
        while not chosen and slot in names:
            slot += "-auto"
        for uid in ids:
            by_id[uid].pop("path", None)
            by_id[uid]["slot"] = slot
    template = {"templateVersion": 1, "project": design}
    describe(template)
    return template


def shorten(project, ratio):
    """Uniformly shorten the edit to fit the tightest replacement source."""
    fps = project.get("fps", 30)
    for c in project["clips"]:
        first = round(c["at"] * ratio * fps)
        after = round((c["at"] + c["duration"]) * ratio * fps)
        if first >= after:
            raise ValueError("A replacement is too short to fit the design at this frame rate")
        c["at"] = first / fps
        factor = (after - first) / fps / c["duration"]
        c["duration"] = (after - first) / fps
        for key in c.get("keyframes", []):
            key["t"] *= factor
        for field in ("fadeIn", "fadeOut"):
            if field in c:
                c[field] *= factor


def fill(template, values, destination, fit=False, name=None):
    slots = describe(template)
    required = {key for key, desc in slots.items() if desc["kind"] != "text"}
    if required - values.keys():
        raise ValueError("Missing slots: " + ", ".join(sorted(required - values.keys())))
    if values.keys() - slots.keys():
        raise ValueError("Unknown slots: " + ", ".join(sorted(values.keys() - slots.keys())))
    project = copy.deepcopy(template["project"])
    if name is not None:
        project["name"] = name
    ratio = 1
    for clip in project["clips"]:
        key = clip.pop("slot")
        if clip["kind"] == "text":
            clip["text"] = values.get(key, clip["text"])
            continue
        source = Path(values[key]).expanduser().resolve(strict=True)
        meta = media_info(source)
        kinds = ("image", "video") if clip["kind"] == "visual" else (clip["kind"],)
        if meta["kind"] not in kinds:
            raise ValueError(f"Slot {key} needs {' or '.join(kinds)}")
        clip.update(path=str(source), kind=meta["kind"])
        if fit and meta["kind"] != "image":
            left = meta["duration"] - clip.get("offset", 0)
            ratio = min(ratio, left / (clip["duration"] * clip.get("speed", 1)))
    if ratio < 1:
        shorten(project, ratio)
    validate(project, destination.resolve())
    return portable(project, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    listing = modes.add_parser("list", help="List built-in templates and a local template directory")
    listing.add_argument("--library", type=Path)
    save = modes.add_parser("save", help="Turn an existing project into a template")
    save.add_argument("project", type=Path)
    save.add_argument("--slot", action="append", default=[], metavar="NAME=CLIP_ID")
    show = modes.add_parser("show", help="Show the input slots and timing requirements")
    create = modes.add_parser("create", help="Instantiate an editable project")
    for mode in (show, create):
        mode.add_argument("template", help="Built-in name or template JSON path")
    create.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    create.add_argument("--fit", action="store_true", help="Shorten all timings to fit shorter sources")
    create.add_argument("--name")
    for mode in (save, create):
        mode.add_argument("-o", "--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "list":
            roots = [BUILTINS] + ([args.library.expanduser()] if args.library else [])
            for root in roots:
                if not root.is_dir():
                    raise ValueError(f"Missing library: {root}")
                for path in sorted(root.glob("*.json")):
                    data = load(path)
                    if isinstance(data, dict) and data.get("templateVersion") == 1:
                        print(path.stem if root == BUILTINS else str(path), ", ".join(describe(data)))
            return
        if args.action == "save":
            source = args.project.expanduser().resolve(strict=True)
            result = save_design(load(source), source.parent, fields(args.slot))
        else:
            source = Path(args.template)
            if source.name == args.template and not source.suffix:
                source = BUILTINS / (args.template + ".json")
            template = load(source)
            if args.action == "show":
                print(json.dumps(describe(template), ensure_ascii=False, indent=2))
                return
            result = fill(template, fields(args.set), args.out.expanduser().parent, args.fit, args.name)
        write(args.out.expanduser(), result)
        print(args.out.expanduser().resolve())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
