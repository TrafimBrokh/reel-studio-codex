"""Run independent batches of v2 timeline renders, one project at a time."""
import argparse
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from project import MEDIA, portable, validate

HERE = Path(__file__).resolve()
ENGINE = HERE.with_name("timeline.py")
ASSET_NAME = r"m[0-9]+\.(?:" + "|".join(MEDIA) + ")"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def bundle(project):
    """Use the strict timeline allowlist, then remove local paths, title and IDs."""
    data = validate(project, Path.cwd())
    data["name"] = "Render"
    data.pop("markers", None)  # Keep private editorial notes local.
    for row in data.get("trackSettings", {}).values():
        row.pop("name", None)
        row.pop("group", None)
    files = {}
    for i, clip in enumerate(data["clips"]):
        clip["id"] = f"clip{i}"
        if "path" in clip:
            path = Path(clip["path"])
            clip["path"] = files.setdefault(path, f"m{len(files)}{path.suffix.lower()}")
    return data, files


def host_configured(alias):
    config = Path.home()/".ssh"/"config"
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", alias):
        raise ValueError("Use a named SSH host alias")
    if config.is_file():
        for line in config.read_text(encoding="utf-8").splitlines():
            if re.match(r"^\s*Host\s+", line, re.I) and alias in shlex.split(line, comments=True)[1:]:
                return True
    return False


def engine(project, dest, options):
    args = [sys.executable, "-B", str(ENGINE), "render", str(project), "--out", str(dest),
            "--format", options["format"]]
    if options["size"]:
        args += ["--size", options["size"]]
    if options["duck"]:
        args.append("--duck")
    subprocess.run(args, stdout=sys.stderr, check=True)
    if not (dest / ("export." + options["format"])).stat().st_size:
        raise ValueError("Empty export")


def pack(stream, items):
    """Use synthetic names and omit local filesystem metadata."""
    with tarfile.open(fileobj=stream, mode="w|") as archive:
        for name, item in items:
            with (io.BytesIO(item) if isinstance(item, bytes) else item.open("rb")) as source:
                header = tarfile.TarInfo(name)
                header.size = len(item) if isinstance(item, bytes) else os.fstat(source.fileno()).st_size
                archive.addfile(header, source)


def unpack(stream, folder, pattern):
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for item in archive:
            if not item.isfile() or not re.fullmatch(pattern, item.name):
                raise ValueError("Unexpected render archive entry")
            with archive.extractfile(item) as src, (folder/item.name).open("xb") as dest:
                shutil.copyfileobj(src, dest)
    # A tar reader may stop on the first zero block before the pipe has reached EOF.
    while stream.read(10240):
        pass


def receive(args):
    # The preinstalled copy runs this isolated worker on the chosen Mac.
    os.environ["PATH"] = os.environ.get("PATH", "") + ":/opt/homebrew/bin:/usr/local/bin"
    with tempfile.TemporaryDirectory(prefix="reel-job-") as tmp:
        folder = Path(tmp)
        unpack(sys.stdin.buffer, folder, ASSET_NAME + r"|project\.json")
        for clip in read(folder/"project.json")["clips"]:
            if clip["kind"] != "text" and not re.fullmatch(ASSET_NAME, clip["path"]):
                raise ValueError("Unexpected asset name")
        dest = folder/"result"
        engine(folder/"project.json", dest, vars(args))
        names = ["export." + args.format, "build.md", "captions.srt"]
        pack(sys.stdout.buffer, [(n, dest/n) for n in names if (dest/n).is_file()])


def remote(project, dest, options):
    if options["dry_run"] or not options["allow_upload"] or not host_configured(options["ssh"]):
        raise ValueError("Remote transfer requires explicit approval and an existing SSH alias")
    data, files = bundle(project)
    program = Path(options["remote_script"]).with_name("jobs.py")
    cmd = ["python3", "-B", str(program), "_receive", "--format", options["format"]]
    if options["size"]:
        cmd += ["--size", options["size"]]
    if options["duck"]:
        cmd.append("--duck")
    ssh = ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oForwardAgent=no",
           "-oClearAllForwardings=yes", "-oConnectTimeout=15", "-oServerAliveInterval=30",
           "--", options["ssh"], shlex.join(cmd)]
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        results = Path(tmp)/"incoming"
        results.mkdir()
        with subprocess.Popen(ssh, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                pack(process.stdin, [("project.json", dump(data).encode())] + [(n, p) for p, n in files.items()])
                process.stdin.close()
                unpack(process.stdout, results, r"export\." + options["format"] + r"|build\.md|captions\.srt")
                if process.wait() or not (results/("export." + options["format"])).stat().st_size:
                    raise ValueError("Remote render failed")
            except BaseException:
                process.kill()
                raise
        if options["size"]:
            # Match the title scaling applied by timeline.render at export.
            w, h = map(int, options["size"].split("x"))
            ratio = min(w/project["width"], h/project["height"])
            for clip in project["clips"]:
                if clip["kind"] == "text":
                    clip["fontSize"] = min(1200, max(1, round(clip["fontSize"] * ratio)))
            project.update(width=w, height=h)
        (results/"project.json").write_text(dump(portable(project, dest)), encoding="utf-8")
        results.rename(dest)


def save(folder, state):
    temp = folder/".status.tmp"
    temp.write_text(dump(state), encoding="utf-8")
    temp.replace(folder/"status.json")


def work():
    payload = json.load(sys.stdin)
    options, state = payload["options"], payload["state"]
    folder = Path(options["out"])
    state.update(pid=os.getpid(), state="running")
    for item, project in zip(state["jobs"], payload["projects"]):
        item["state"] = "running"
        save(folder, state)
        dest = folder/item["id"]
        try:
            if options["ssh"]:
                remote(project, dest, options)
            else:
                engine(folder/"inputs"/(item["id"]+".json"), dest, options)
            item.update(state="done", result=str(dest/("export." + options["format"])))
        except Exception as error:
            item.update(state="error", error=str(error))
            print(error, file=sys.stderr, flush=True)
        save(folder, state)
    state["state"] = "done" if all(j["state"] == "done" for j in state["jobs"]) else "error"
    save(folder, state)


def submit(args):
    out = Path(args.out).resolve()
    if out.exists():
        raise ValueError("Choose a fresh output directory")
    if args.ssh:
        if not args.remote_script or not Path(args.remote_script).is_absolute() or Path(args.remote_script).name != "timeline.py":
            raise ValueError("Provide --remote-script /absolute/path/to/timeline.py")
        if not args.dry_run and not args.allow_upload:
            raise ValueError("Review --dry-run before authorizing a transfer with --allow-upload")
        if not args.dry_run and not host_configured(args.ssh):
            raise ValueError("Expected an explicit Host alias in ~/.ssh/config")
    elif args.allow_upload or args.remote_script:
        raise ValueError("Remote options require --ssh ALIAS")
    projects, jobs = [], []
    for i, path in enumerate(args.projects, 1):
        source = Path(path).resolve(strict=True)
        project = validate(read(source), source.parent)
        item = {"id": f"{i:03}", "project": str(source), "state": "queued"}
        if args.ssh:
            data, files = bundle(project)
            item["uploads"] = [{"path": str(p), "bytes": p.stat().st_size} for p in files]
            if args.dry_run:
                item["remote_project"] = data
        jobs.append(item)
        projects.append(project)
    state = {"state": "queued", "out": str(out), "ssh": args.ssh, "jobs": jobs}
    if args.dry_run:
        state.update(state="preview", format=args.format, size=args.size, remote_script=args.remote_script)
        print(dump(state))
        return
    args.out = str(out)
    payload = dump(dict(options=vars(args), projects=projects, state=state)).encode()
    out.mkdir(mode=0o700, parents=True)
    (out/"inputs").mkdir()
    for item, project in zip(jobs, projects):
        (out/"inputs"/(item["id"]+".json")).write_text(dump(project), encoding="utf-8")
    save(out, state)
    with (out/"worker.log").open("xb") as log:
        proc = subprocess.Popen([sys.executable, "-B", str(HERE), "_work"], stdin=subprocess.PIPE,
                                stdout=log, stderr=log, start_new_session=True, cwd=out)
        with proc.stdin:
            proc.stdin.write(payload)
    print(dump({"pid": proc.pid, "status": str(out/"status.json")}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    s = commands.add_parser("submit", help="Render one or more local projects in order")
    s.add_argument("projects", nargs="+")
    s.add_argument("--out", required=True)
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--ssh", help="Exact alias from ~/.ssh/config")
    s.add_argument("--remote-script", help="Absolute path to timeline.py on a preconfigured render Mac")
    s.add_argument("--allow-upload", action="store_true")
    for p in (s, commands.add_parser("_receive")):
        p.add_argument("--format", choices=["mp4", "webm"], default="mp4")
        p.add_argument("--size", type=str, metavar="WIDTHxHEIGHT")
        p.add_argument("--duck", action="store_true", help="Lower separate audio under dialogue")
    commands.add_parser("status").add_argument("folder", type=Path)
    commands.add_parser("_work")
    args = parser.parse_args()
    try:
        if getattr(args, "size", None) and not re.fullmatch(r"\d{2,4}x\d{2,4}", args.size):
            raise ValueError("Use WIDTHxHEIGHT in pixels")
        if args.action == "submit":
            submit(args)
        elif args.action == "_work":
            work()
        elif args.action == "_receive":
            receive(args)
        else:
            state = read(args.folder/"status.json")
            if state["state"] == "running":
                try:
                    os.kill(state["pid"], 0)
                except ProcessLookupError:
                    state["state"] = "interrupted"
            print(dump(state))
    except (ValueError, KeyError, TypeError, OSError, AttributeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
