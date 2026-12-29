"""Move one mobile-compatible v2 edit with all referenced media in a .reelpack file."""
import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile

from project import MEDIA, validate

MAGIC = b"REELPK01"
LIMIT = 2 * 1024**3
HEADER_LIMIT = 4 * 1024**2


def check(ok):
    if not ok:
        raise ValueError("Invalid mobile bundle or size exceeded")


def references(project):
    check(project.get("mobile", {}).get("version") == 1 and project["version"] == 2)
    result = {}
    for clip in project["clips"]:
        if clip["kind"] == "text":
            check("path" not in clip)
            continue
        name = clip["path"]
        check(isinstance(name, str) and name.isprintable() and "\\" not in name
              and clip["kind"] in {"audio", "video"}
              and MEDIA.get(Path(name).suffix[1:].lower()) == clip["kind"])
        result.setdefault(name, []).append(clip)
    check(result)
    return result


def pack(path, out):
    check(not path.is_symlink() and path.is_file() and path.stat().st_size <= HEADER_LIMIT)
    root = path.parent.resolve()
    raw_project = path.read_bytes()
    data = json.loads(raw_project)
    files, rows = [], []
    for i, (name, clips) in enumerate(references(data).items()):
        path = root/name
        check(path == path.resolve(strict=True) and root in path.parents and path.is_file())
        bundle_name = f"clip-{i:04d}{path.suffix.lower()}"
        rows.append(dict(name=bundle_name, size=path.stat().st_size))
        files.append(path)
        for clip in clips:
            clip["path"] = bundle_name
    # Validate only after checking every path stays inside the selected project.
    validate(json.loads(raw_project), root)
    check(out.suffix.lower() == ".reelpack")
    raw = json.dumps(dict(project=data, files=rows), ensure_ascii=False, allow_nan=False).encode()
    check(len(raw) <= HEADER_LIMIT and sum(row["size"] for row in rows) + 12 + len(raw) <= LIMIT)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        dest = Path(temp)/"bundle"
        with dest.open("xb") as target:
            target.write(MAGIC + struct.pack(">I", len(raw)) + raw)
            for source, row in zip(files, rows):
                with source.open("rb") as stream:
                    before = target.tell()
                    shutil.copyfileobj(stream, target)
                    check(target.tell() - before == row["size"])
        os.link(dest, out)
    return out


def unpack(bundle, out):
    check(bundle.is_file() and not bundle.is_symlink() and bundle.stat().st_size <= LIMIT)
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a new project folder")
    with bundle.open("rb") as stream, tempfile.TemporaryDirectory(dir=out.parent) as temp:
        check(stream.read(8) == MAGIC)
        size = int.from_bytes(stream.read(4), "big")
        check(0 < size <= HEADER_LIMIT)
        header = json.loads(stream.read(size))
        data = header["project"]
        pending = references(data)
        folder = Path(temp)/"project"
        folder.mkdir(mode=0o700)
        for i, row in enumerate(header["files"]):
            name, left = row["name"], row["size"]
            check(name in pending and Path(name).name == name and type(left) is int and left > 0)
            local = f"clip-{i:04d}{Path(name).suffix.lower()}"
            for clip in pending.pop(name):
                clip["path"] = local
            with (folder/local).open("xb") as file:
                while left:
                    block = stream.read(min(left, 1024**2))
                    check(block)
                    file.write(block)
                    left -= len(block)
        check(not pending and not stream.read(1))
        validate(data, folder)
        (folder/"project.json").write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2),
                                           encoding="utf-8")
        folder.rename(out)
    return out/"project.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pack", "unpack"))
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        print((pack if args.action == "pack" else unpack)(args.source, args.out))
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
