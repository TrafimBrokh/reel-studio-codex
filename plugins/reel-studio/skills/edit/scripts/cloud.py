"""Submit a durable, detached render to a preconfigured private Mac over SSH."""
import argparse
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

import jobs
from reel import dimensions, probe

HERE = Path(__file__).resolve()
FORMATS = ("mp4", "webm")


def job_id(value):
    if not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Invalid job ID")
    return value


def workspace(key):
    root = Path.home()/".reel-studio-cloud"
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise ValueError("Expected a private cloud directory owned by this user")
    path = root/job_id(key)
    if path.is_symlink():
        raise ValueError("Unexpected job symlink")
    return path


def status(folder):
    state = jobs.read(folder/"status.json")
    if state["job"] != folder.name:
        raise ValueError("Wrong render workspace")
    if state["state"] in ("running", "queued"):
        try:
            os.kill(state["pid"], 0)
        except ProcessLookupError:
            state["state"] = "interrupted"
    return state


def worker(folder):
    state = status(folder)
    if state["state"] != "queued":
        raise ValueError("This job has already started")
    state.update(state="running", pid=os.getpid())
    jobs.save(folder, state)
    try:
        jobs.engine(folder/"project.json", folder/"result",
                    dict(format=state["format"], duck=state["duck"], size=None))
        video = folder/"result"/("export." + state["format"])
        state.update(state="done", bytes=video.stat().st_size)
    except Exception as exc:
        state.update(state="error", error=str(exc)[:800])
    jobs.save(folder, state)


def accept(folder, args):
    folder.mkdir(mode=0o700)
    try:
        jobs.unpack(sys.stdin.buffer, folder, jobs.ASSET_NAME + r"|project\.json")
        for clip in jobs.read(folder/"project.json")["clips"]:
            if clip["kind"] != "text" and not re.fullmatch(jobs.ASSET_NAME, clip["path"]):
                raise ValueError("Unexpected media path")
        jobs.save(folder, dict(job=folder.name, state="queued", pid=os.getpid(),
                               format=args.format, duck=args.duck))
        # Never pass the SSH session's file descriptors or controlling terminal
        # to the worker. SSH can exit as soon as the worker acknowledges startup.
        with (folder/"worker.log").open("xb") as log:
            process = subprocess.Popen([sys.executable, "-B", str(HERE), "_work", folder.name],
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                       cwd=folder, start_new_session=True, close_fds=True)
    except BaseException:
        shutil.rmtree(folder)
        raise
    deadline = time.monotonic() + 30
    while status(folder)["state"] == "queued":
        if process.poll() is not None or time.monotonic() > deadline:
            raise ValueError("No worker acknowledgement. Check status with the saved receipt.")
        time.sleep(.025)


def serve():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("_work", "submit", "status", "retrieve", "cleanup"))
    parser.add_argument("key")
    parser.add_argument("--format", choices=FORMATS, default="mp4")
    parser.add_argument("--duck", action="store_true")
    parser.add_argument("--confirm")
    args = parser.parse_args(sys.argv[1:] if sys.argv[1] == "_work" else sys.argv[2:])
    os.umask(0o077)
    os.environ["PATH"] = os.environ.get("PATH", "") + ":/opt/homebrew/bin:/usr/local/bin"
    folder = workspace(args.key)
    if args.action == "_work":
        return worker(folder)
    if args.action == "submit":
        accept(folder, args)
    state = status(folder)
    if args.action == "retrieve":
        if state["state"] != "done" or state["format"] not in FORMATS:
            raise ValueError("Wait for a completed render")
        dest = folder/"result"
        names = ("export." + state["format"], "captions.srt", "build.md")
        jobs.pack(sys.stdout.buffer, [(n, dest/n) for n in names if (dest/n).is_file()])
        return
    if args.action == "cleanup":
        if args.confirm != folder.name:
            raise ValueError("Confirm the exact job ID from status")
        if state["state"] not in ("done", "error", "interrupted"):
            raise ValueError("Cannot remove an active render")
        shutil.rmtree(folder)
        state["state"] = "removed"
    print(jobs.dump(state))


def command(args, receipt, action):
    if (args.ssh, args.remote_script) != (receipt["host"], receipt["script"]):
        raise ValueError("Use the original host and remote script")
    if not jobs.host_configured(args.ssh):
        raise ValueError("Expected an explicit Host alias in ~/.ssh/config")
    program = Path(args.remote_script).with_name("cloud.py")
    remote = ["python3", "-B", str(program), "_serve", action, job_id(receipt["job"])]
    if action == "submit":
        remote.extend(("--format", args.format))
        if args.duck:
            remote.append("--duck")
    if action == "cleanup":
        remote.extend(("--confirm", args.confirm))
    return ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oForwardAgent=no",
            "-oClearAllForwardings=yes", "-oConnectTimeout=15", "-oServerAliveInterval=30",
            "--", args.ssh, shlex.join(remote)]


def request(args, receipt, action, items=None):
    cmd = command(args, receipt, action)
    with subprocess.Popen(cmd, stdin=subprocess.PIPE if items else subprocess.DEVNULL,
                          stdout=subprocess.PIPE) as proc:
        try:
            if items:
                with proc.stdin:
                    jobs.pack(proc.stdin, items)
            state = json.load(proc.stdout)
            if proc.wait() or state["job"] != receipt["job"]:
                raise ValueError("Remote command failed or returned a different job")
            return state
        except BaseException:
            proc.kill()
            raise


def submit(args):
    if not (args.dry_run or args.allow_upload):
        raise ValueError("Preview with --dry-run. Transfer needs --allow-upload.")
    source = args.project.expanduser().resolve(strict=True)
    project = jobs.validate(jobs.read(source), source.parent)
    if args.size:
        w, h = dimensions(project, args.size)
        ratio = min(w/project["width"], h/project["height"])
        for clip in project["clips"]:
            if clip["kind"] == "text":
                clip["fontSize"] = min(1200, max(1, round(clip["fontSize"] * ratio)))
        project.update(width=w, height=h)
    data, files = jobs.bundle(project)
    route = dict(host=args.ssh, script=args.remote_script, format=args.format, duck=args.duck)
    if args.dry_run:
        return dict(route, state="preview", remote_project=data,
                    uploads=[dict(path=str(p), bytes=p.stat().st_size) for p in files])
    receipt = dict(route, job=secrets.token_hex(16), project=project)
    command(args, receipt, "submit")  # Check the route before writing the receipt.
    # Record the job ID before upload so a dropped acknowledgement is recoverable.
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(args.receipt, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
        file.write(jobs.dump(receipt).encode())
    items = [("project.json", jobs.dump(data).encode())] + [(n, p) for p, n in files.items()]
    return request(args, receipt, "submit", items)


def retrieve(args, receipt):
    output = args.out.expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh output directory")
    state = request(args, receipt, "status")
    if state["state"] != "done" or state["format"] not in FORMATS:
        raise ValueError("Wait for a completed render")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        result = Path(tmp)/"result"
        result.mkdir()
        cmd = command(args, receipt, "retrieve")
        with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as proc:
            try:
                jobs.unpack(proc.stdout, result, r"export\." + state["format"] + r"|build\.md|captions\.srt")
                if proc.wait():
                    raise ValueError("Download failed")
            except BaseException:
                proc.kill()
                raise
        video = result/("export." + state["format"])
        project = receipt["project"]
        info = probe(video)
        if (video.stat().st_size != state["bytes"] or state["format"] != receipt["format"]
                or (info["width"], info["height"]) != (project["width"], project["height"])):
            raise ValueError("The export does not match the render receipt")
        (result/"project.json").write_text(jobs.dump(jobs.portable(project, output)), encoding="utf-8")
        result.rename(output)
    return dict(job=state["job"], state="retrieved", export=str(output/video.name))


def client(parser):
    parser.add_argument("--ssh", required=True, help="Preconfigured SSH host alias")
    parser.add_argument("--remote-script", required=True, help="Absolute remote path to timeline.py")
    commands = parser.add_subparsers(dest="action", required=True)
    submitter = commands.add_parser("submit")
    submitter.add_argument("project", type=Path)
    submitter.add_argument("--receipt", type=Path, required=True, help="New local receipt file")
    submitter.add_argument("--size")
    submitter.add_argument("--format", choices=FORMATS, default="mp4")
    submitter.add_argument("--duck", action="store_true")
    auth = submitter.add_mutually_exclusive_group()
    auth.add_argument("--dry-run", action="store_true")
    auth.add_argument("--allow-upload", action="store_true")
    for action in ("status", "retrieve", "cleanup"):
        sub = commands.add_parser(action)
        sub.add_argument("receipt", type=Path)
        if action == "retrieve":
            sub.add_argument("--out", type=Path, required=True)
        if action == "cleanup":
            sub.add_argument("--confirm", required=True, help="Exact job ID from status")
    args = parser.parse_args()
    script = Path(args.remote_script)
    if not script.is_absolute() or script.name != "timeline.py":
        raise ValueError("Provide the absolute remote path to timeline.py")
    if args.action == "submit":
        return submit(args)
    receipt = jobs.read(args.receipt)
    if args.action == "cleanup" and args.confirm != receipt["job"]:
        raise ValueError("Confirm the exact job ID from status")
    if args.action == "retrieve":
        return retrieve(args, receipt)
    return request(args, receipt, args.action)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    try:
        if sys.argv[1:2] in (["_serve"], ["_work"]):
            serve()
        else:
            print(jobs.dump(client(cli)))
    except (ValueError, KeyError, TypeError, OSError, AttributeError, EOFError,
            tarfile.TarError, subprocess.SubprocessError) as error:
        cli.error(str(error))
