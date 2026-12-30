"""Share immutable media and searchable collections across Reel Studio projects."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile

import dropbox_media as db
import footage_search
import project
import scenes
import semantic
from transfer_http import MIB, metadata, request, run_cli

MAX_MANIFEST = 32 * MIB
FILE = re.compile(r"([0-9a-f]{64})\.(json|blob)")


def digest(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Expected a complete library ID")
    return value


def content_hash(stream, output=None, limit=None):
    """Use Dropbox's 4 MiB block hash for local identity and server verification."""
    h = hashlib.sha256()
    size = 0
    while True:
        chunk = stream.read(4 * MIB)
        if not chunk:
            break
        size += len(chunk)
        if limit is not None and size > limit:
            raise ValueError("Larger than advertised size")
        h.update(hashlib.sha256(chunk).digest())
        if output is not None:
            output.write(chunk)
    if not size or (limit is not None and size != limit):
        raise ValueError("Empty or incomplete library file")
    return h.hexdigest()


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected local library file {path.name}. Pull its snapshot first.")
    return path


def verify(path, size=None):
    with regular(path).open("rb") as stream:
        if content_hash(stream, limit=size) != path.stem:
            raise ValueError(f"Content hash mismatch for {path.name}")


def install(stream, dest, key, size):
    """Publish a verified file atomically without replacing existing data."""
    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=dest.parent, suffix=dest.suffix) as temp:
        if content_hash(stream, temp, size) != key:
            raise ValueError(f"Content hash mismatch for {dest.name}")
        temp.flush()
        if dest.suffix.lower()[1:] in project.MEDIA:
            project.media_info(Path(temp.name))
        os.link(temp.name, dest)


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def binding(clip):
    # Stable when the project moves, even with repeated filenames on different tracks.
    return hashlib.sha256(encode([clip["id"], clip["kind"], clip["path"]])).hexdigest()


def check_manifest(data):
    if (not isinstance(data, dict) or data["version"] != 1 or
            not isinstance(data["assets"], dict) or not data["assets"] or
            not isinstance(data["refs"], dict) or not isinstance(data["scenes"], list)):
        raise ValueError("Invalid media library manifest")
    project.string(data["name"], 200, "collection name")
    for key, asset in data["assets"].items():
        digest(key)
        if (type(asset["bytes"]) is not int or asset["bytes"] <= 0 or
                asset["ext"] not in project.MEDIA or not isinstance(asset["aliases"], list) or
                not all(isinstance(s, str) and Path(s).name == s for s in asset["aliases"])):
            raise ValueError("Invalid media library asset")
    for ref in data["refs"]:
        digest(ref)
    if set(data["refs"].values()) != data["assets"].keys():
        raise ValueError("Invalid media bindings")
    for shot in data["scenes"]:
        if (shot["asset"] not in data["assets"] or not 0 <= shot["start"] < shot["end"] or
                not isinstance(shot["labels"], list) or
                not all(isinstance(v, str) for v in [*shot["labels"], shot["ocr"],
                                                      shot["speech"], shot["description"]])):
            raise ValueError("Invalid scene reference")
        if "clip" in shot:
            vec = shot["clip"]
            if not isinstance(vec, dict) or "image" not in vec or vec.keys() - {"image", "description"}:
                raise ValueError("Invalid CLIP fields")
            for value in vec.values():
                # semantic.pack stores 512 float32 values in Base64.
                if not isinstance(value, str) or len(value) != 2732:
                    raise ValueError("Invalid CLIP vector size")
    return data


def decode(raw, key):
    if content_hash(io.BytesIO(raw)) != key:
        raise ValueError("Manifest content hash mismatch")
    try:
        return check_manifest(json.loads(raw))
    except (RecursionError, KeyError, TypeError) as err:
        raise ValueError("Invalid media library manifest") from err


def manifest(root, key):
    path = regular(root / (digest(key) + ".json"))
    if path.stat().st_size > MAX_MANIFEST:
        raise ValueError("Manifest exceeds 32 MiB")
    return decode(path.read_bytes(), key)


def indexed_shots(folder, paths):
    data = semantic.read(folder)
    vectors = {}
    if (folder/"clip.json").exists():
        model = json.loads((folder/"clip.json").read_bytes())
        if model["revision"] != semantic.REVISION:
            raise ValueError("Rebuild CLIP vectors with the current semantic.py")
        vectors = model["vectors"]
    shots = []
    for row in data["scenes"]:
        key = paths.get((folder/row["path"]).resolve())
        if not key:
            continue
        shot = {k: row[k] for k in ("start", "end", "labels", "ocr", "speech")}
        shot.update(asset=key, description=row.get("description", ""))
        if row["id"] in vectors:
            vec = vectors[row["id"]]
            shot["clip"] = {k: vec[k] for k in ("image", "description") if k in vec}
            for vector in shot["clip"].values():
                semantic.unit(vector)
        shots.append(shot)
    if not shots:
        raise ValueError("The supplied scene index has no media from this project")
    return shots


def add(root, args):
    source = args.project.expanduser().resolve(strict=True)
    data = json.loads(source.read_bytes())
    checked = project.validate(data, source.parent)
    paths, sources, assets, refs = {}, {}, {}, {}
    for raw, clip in zip(data["clips"], checked["clips"]):
        if clip["kind"] == "text":
            continue
        path = Path(clip["path"])
        if path not in paths:
            with path.open("rb") as stream:
                paths[path] = content_hash(stream)
        key = paths[path]
        sources[key] = path
        asset = assets.setdefault(key, dict(ext=path.suffix.lower()[1:],
                                            bytes=path.stat().st_size, aliases=[]))
        alias = Path(raw["path"]).name
        if alias not in asset["aliases"]:
            asset["aliases"].append(alias)
        refs[binding(raw)] = key
    if not assets:
        raise ValueError("Choose a project containing media")
    name = project.string(args.name, 200, "collection name")
    shots = indexed_shots(args.index.expanduser().resolve(), paths) if args.index else []
    record = dict(version=1, name=name, assets=assets, refs=refs, scenes=shots)
    if any("clip" in shot for shot in shots):
        record["clipRevision"] = semantic.REVISION
    raw = encode(check_manifest(record))
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Manifest exceeds 32 MiB. Use a smaller scene index.")
    snap = content_hash(io.BytesIO(raw))
    if args.copy:
        for key, path in sources.items():
            dest = root/(key + ".blob")
            if dest.exists():
                verify(dest, assets[key]["bytes"])
            else:
                with path.open("rb") as stream:
                    install(stream, dest, key, assets[key]["bytes"])
        target = root/(snap + ".json")
        if target.exists():
            verify(target)
        else:
            install(io.BytesIO(raw), target, snap, len(raw))
    return dict(preview=not args.copy, snapshot=snap, project=name, assets=assets, scenes=len(shots))


def catalog(root):
    for path in sorted(root.glob("*.json")):
        if FILE.fullmatch(path.name):
            yield path.stem, manifest(root, path.stem)


def inventory(root):
    rows = {}
    for snap, data in catalog(root):
        for key, asset in data["assets"].items():
            path = root/(key+".blob")
            row = rows.setdefault(key, dict(asset=key, ext=asset["ext"], bytes=asset["bytes"],
                                            aliases=[], projects=[], local=path.is_file() and not path.is_symlink()))
            row["aliases"] = sorted(set(row["aliases"] + asset["aliases"]))
            row["projects"].append(dict(name=data["name"], snapshot=snap))
    return list(rows.values())


def search(root, args):
    if args.limit < 1:
        raise ValueError("Use a positive --limit")
    rows, vectors = [], {}
    for snap, data in catalog(root):
        for shot in data["scenes"]:
            row = dict(shot, id=str(len(rows)), snapshot=snap, project=data["name"],
                       aliases=data["assets"][shot["asset"]]["aliases"])
            vec = row.pop("clip", None)
            if args.semantic:
                if not vec or data.get("clipRevision") != semantic.REVISION:
                    continue
                vectors[row["id"]] = vec
            if row["description"] and row["description"] not in row["labels"]:
                row["labels"].append(row["description"])
            rows.append(row)
    if args.semantic:
        if not rows:
            raise ValueError("Add a semantic.py index to enable CLIP search")
        semantic.models()
        embeddings = dict(vectors=vectors, revision=semantic.REVISION)
        try:
            hits = semantic.rank(dict(scenes=rows), embeddings, args.query, semantic.text_encoder())
        except ImportError as err:
            raise ValueError("Use the Python environment configured for semantic.py") from err
    else:
        hits = scenes.rank(rows, args.query)
    return hits[:args.limit]


def extract(root, key, asset, out):
    if out.suffix.lower() != "." + asset["ext"]:
        raise ValueError(f"Use a fresh .{asset['ext']} file")
    with regular(root/(digest(key)+".blob")).open("rb") as stream:
        install(stream, out, key, asset["bytes"])


def relink(root, args):
    data = manifest(root, args.snapshot)
    original = json.loads(args.project.expanduser().read_bytes())
    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("Choose a fresh output directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)/"restored"
        work.mkdir()
        copied = set()
        for clip in original["clips"]:
            if clip["kind"] == "text":
                continue
            key = data["refs"].get(binding(clip))
            if not key:
                raise ValueError("Project media bindings differ from this snapshot")
            asset = data["assets"][key]
            clip["path"] = "media/" + key + "." + asset["ext"]
            if key not in copied:
                extract(root, key, asset, work/clip["path"])
                copied.add(key)
        project.validate(original, work)
        (work/"project.json").write_bytes(encode(original) + b"\n")
        work.rename(out)
    return dict(project=str(out/"project.json"), media=len(copied))


def remote_files(folder):
    route, params = "list_folder", {"path": folder, "limit": 100}
    files = {}
    while True:
        with request(db.API, "POST", db.BASE + route, encode(params),
                     {"Content-Type": "application/json"}) as response:
            page = metadata(response)
        for obj in page["entries"]:
            name = obj["name"]
            if obj[".tag"] == "file" and FILE.fullmatch(name):
                files[name] = obj
        if not page["has_more"]:
            return files
        route, params = "list_folder/continue", {"cursor": page["cursor"]}


def upload(path, target):
    size = path.stat().st_size
    commit = dict(path=target, mode="add", autorename=False, strict_conflict=True)
    with regular(path).open("rb") as stream:
        first = db.read_chunk(stream, size)
        if size <= db.CHUNK:
            saved = db.send("upload", commit, first)
        else:
            session = db.send("upload_session/start", {"close": False}, first)
            cursor = dict(session_id=session["session_id"], offset=len(first))
            while size - cursor["offset"] > db.CHUNK:
                chunk = db.read_chunk(stream, size - cursor["offset"])
                db.send("upload_session/append_v2", dict(cursor=cursor, close=False), chunk)
                cursor["offset"] += len(chunk)
            saved = db.send("upload_session/finish", dict(cursor=cursor, commit=commit),
                            db.read_chunk(stream, size - cursor["offset"]))
    if saved.get("size") != size or saved.get("content_hash") != path.stem:
        raise ValueError("Unconfirmed upload. Inspect Dropbox before retrying.")


def push(root, args, folder):
    data = manifest(root, args.snapshot)
    paths = [root/(key+".blob") for key in data["assets"]]
    paths.append(root/(args.snapshot+".json"))  # Publish only after all assets are available.
    for path in paths[:-1]:
        verify(path, data["assets"][path.stem]["bytes"])
    plan = dict(preview=not args.allow_upload, destination=folder, snapshot=args.snapshot,
                assets=data["assets"], scenes=len(data["scenes"]))
    if not args.allow_upload:
        return plan
    remote = remote_files(folder)
    sent = []
    for path in paths:
        if path.name in remote:
            if remote[path.name].get("content_hash") != path.stem:
                raise ValueError("Conflicting Dropbox file. No overwrite attempted.")
            continue
        upload(path, folder + "/" + path.name)
        sent.append(path.name)
    return dict(plan, uploaded=sent)


def pull(root, args, folder):
    if args.max_mib < 1:
        raise ValueError("Use a positive --max-mib")
    if args.snapshot:
        digest(args.snapshot)
    if not args.allow_download:
        return dict(preview=True, source=folder, snapshot=args.snapshot, catalogOnly=not args.snapshot)
    files = remote_files(folder)
    remaining = args.max_mib * MIB
    saved = []

    def fetch(name, expected=None):
        nonlocal remaining
        path = root/name
        if path.exists():
            verify(path, expected)
            return
        obj = files.get(name)
        if not obj or obj.get("content_hash") != path.stem:
            raise ValueError(f"Missing or conflicting Dropbox file {name}")
        size = obj["size"]
        if (type(size) is not int or not 0 < size <= remaining or
                (expected is not None and size != expected) or
                (path.suffix == ".json" and size > MAX_MANIFEST)):
            raise ValueError("Unexpected size or download exceeds limits")
        headers = {"Dropbox-API-Arg": json.dumps({"path": folder + "/" + name})}
        with request(db.CONTENT, "POST", db.BASE + "download", headers=headers) as response:
            if path.suffix == ".json":
                raw = response.read(size + 1)
                decode(raw, path.stem)  # Reject corrupt metadata before adding it to the catalog.
                install(io.BytesIO(raw), path, path.stem, size)
            else:
                install(response, path, path.stem, size)
        saved.append(name)
        remaining -= size

    if args.snapshot:
        fetch(args.snapshot+".json")
        for key, asset in manifest(root, args.snapshot)["assets"].items():
            fetch(key+".blob", asset["bytes"])
    else:
        for name in sorted(files):
            if name.endswith(".json"):
                fetch(name)
                manifest(root, Path(name).stem)
    return dict(downloaded=saved, catalogOnly=not args.snapshot)


def dispatch(args):
    if args.command in ("find", "annotate", "reuse"):
        return footage_search.dispatch(args.library.expanduser().absolute(), args)
    root = args.library.expanduser().resolve()
    if args.command == "add":
        return add(root, args)
    if args.command == "list":
        rows = inventory(root)
        if args.filter:
            query = args.filter.casefold()
            rows = [r for r in rows if any(query in s.casefold() for s in
                    r["aliases"] + [p["name"] for p in r["projects"]])]
        return rows
    if args.command == "search":
        return search(root, args)
    if args.command == "get":
        for row in inventory(root):
            if row["asset"] == args.asset:
                extract(root, args.asset, row, args.out.expanduser())
                return dict(file=str(args.out))
        raise ValueError("Unknown asset ID")
    if args.command == "relink":
        return relink(root, args)
    folder = db.remote_path(args.dropbox)
    return push(root, args, folder) if args.command == "push" else pull(root, args, folder)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--library", type=Path, required=True, help="Local or synced folder")
    modes = parser.add_subparsers(dest="command", required=True)
    footage_search.add_commands(modes)
    add_cmd = modes.add_parser("add", allow_abbrev=False)
    add_cmd.add_argument("project", type=Path)
    add_cmd.add_argument("--name", required=True)
    add_cmd.add_argument("--index", type=Path, help="Optional scenes.py or semantic.py directory")
    add_cmd.add_argument("--copy", action="store_true", help="Copy media and manifest into library")
    ls = modes.add_parser("list")
    ls.add_argument("--filter", help="Match a filename or project name")
    find = modes.add_parser("search")
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=10)
    find.add_argument("--semantic", action="store_true")
    get = modes.add_parser("get")
    get.add_argument("asset")
    get.add_argument("--out", type=Path, required=True)
    link = modes.add_parser("relink")
    link.add_argument("project", type=Path)
    link.add_argument("--snapshot", required=True)
    link.add_argument("--out", type=Path, required=True)
    send = modes.add_parser("push", allow_abbrev=False)
    send.add_argument("--dropbox", required=True)
    send.add_argument("--snapshot", required=True)
    send.add_argument("--allow-upload", action="store_true")
    receive = modes.add_parser("pull", allow_abbrev=False)
    receive.add_argument("--dropbox", required=True)
    receive.add_argument("--snapshot", help="Include media for one snapshot, otherwise catalog only")
    receive.add_argument("--max-mib", type=int, default=2048)
    receive.add_argument("--allow-download", action="store_true")
    run_cli(parser, dispatch, argv)


if __name__ == "__main__":
    main()
