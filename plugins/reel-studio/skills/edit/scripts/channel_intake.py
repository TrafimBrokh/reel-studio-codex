"""Index selected originals and draft an episode using explicit library cutaways."""
import json
from pathlib import Path
import subprocess
import sys

import channel_workspace as workspace
import footage_records as footage


def _run(script, *args):
    command = [sys.executable, "-B", str(Path(__file__).resolve().with_name(script)), *map(str, args)]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip()[-2000:] or f"{script} failed")
    data = json.loads(result.stdout)
    if not isinstance(data, dict):
        raise ValueError(f"Unexpected response from {script}")
    return data


def ingest(args):
    """Make one local pass. Preserve per-file rejections alongside accepted clips."""
    root, channel = workspace.home(args.home)
    marketing = root / "marketing"
    if args.confirm_silent == args.confirm_original_audio:
        raise ValueError("Confirm the source audio status before ingesting recordings")
    mode = "--confirm-silent" if args.confirm_silent else "--confirm-original-audio"
    report = _run("fetch-media.py", "video", "--library", marketing / "assets",
                  "--folder", marketing / "drop", "--creator=" + channel,
                  "--rights", "owned", mode, *(["--vision"] if args.vision else []))
    return dict(report, home=str(root), channel=channel)


def _cutaway(assets, ident):
    if not footage.ID.fullmatch(ident):
        raise ValueError("Select a complete video ID from this channel")
    path = footage.directory(assets, "video") / (ident + ".info.json")
    record = footage.load_record(path)
    if record["kind"] != "video" or record["rights"] not in ("owned", "authorized"):
        raise ValueError("Only cleared video records can be used as cutaways")
    return footage.verified_file(path, record)


def _source(path):
    path = path.expanduser()
    if path.is_symlink() or not path.is_file():
        raise ValueError("Supply a regular local recording or word file")
    path = path.resolve(strict=True)
    if any(p.name.casefold() in footage.FOLDERS.values() for p in path.parents):
        raise ValueError("Supply originals as --media and select indexed video by --use-clip")
    return path


def draft(args):
    root, channel = workspace.home(args.home)
    folder = workspace.episode(root, args.episode)
    if not folder.is_dir():
        raise ValueError("Start this episode before drafting it")
    context = json.loads(workspace.read_text(folder / "context.json", 4 * 1024 * 1024))
    if (not isinstance(context, dict) or context.get("schema") != 1
            or context.get("channel") != channel
            or context.get("episode") != args.episode
            or not isinstance(context.get("topic"), str) or not context["topic"].strip()):
        raise ValueError("Episode context does not match the selected workspace and episode")
    out = folder / "draft"
    if out.exists() or out.is_symlink():
        raise ValueError("This episode already has a draft destination")
    if len(args.media) > 16 or len(args.use_clip) > 16 or len(set(args.use_clip)) != len(args.use_clip):
        raise ValueError("Use up to 16 recordings and 16 distinct video IDs")
    if len(args.words) > len(args.media):
        raise ValueError("Supply at most one --words per recording")
    if args.hook is not None and not args.short_captions:
        raise ValueError("--hook requires --short-captions")
    if not args.talking_head and (args.words or args.short_captions or args.rapid_opening
                                  or args.intimate or args.trim_fillers or args.adaptive_opening):
        raise ValueError("Word timing and speech editing options require --talking-head")
    marketing = root / "marketing"
    command = ["draft", *map(_source, args.media), "--out", out, "--brief=" + args.brief,
               "--channel=" + channel, "--memory-library", marketing / "feedback"]
    if args.use_clip:
        command.extend(["--cutaway-library", marketing / "assets"])
    for ident in args.use_clip:
        command.extend(["--broll", _cutaway(marketing / "assets", ident)])
    for path in args.words:
        command.extend(["--words", "-" if str(path) == "-" else _source(path)])
    if args.delivery != "off":
        command.extend(["--delivery", args.delivery])
    for option in ("talking_head", "short_captions", "rapid_opening", "adaptive_opening", "intimate", "trim_fillers"):
        if getattr(args, option):
            command.append("--" + option.replace("_", "-"))
    if args.hook is not None:
        command.append("--hook=" + args.hook)
    result = _run("producer.py", *command)
    return dict(result, channel=channel, episode=args.episode, usedClips=args.use_clip)


def register(subparsers):
    intake = subparsers.add_parser("ingest", allow_abbrev=False,
                                   help="Index owned recordings from marketing/drop once")
    intake.set_defaults(handler=ingest)
    audio = intake.add_mutually_exclusive_group(required=True)
    audio.add_argument("--confirm-silent", action="store_true", help="All originals have no audio stream")
    audio.add_argument("--confirm-original-audio", action="store_true",
                       help="Only your own recorded speech or ambience, no music. Copies are silent.")
    intake.add_argument("--vision", action="store_true", help="Include local Apple Vision labels and OCR")

    cut = subparsers.add_parser("draft", allow_abbrev=False, help="Prepare a clean episode preview")
    cut.set_defaults(handler=draft)
    for parser in (intake, cut):
        parser.add_argument("--home", required=True, type=Path)
    from auto_edit import quality_options
    quality_options(cut)
    cut.add_argument("--episode", required=True)
    cut.add_argument("--brief", default="montage", help="Edit instructions for the local producer")
    cut.add_argument("--media", type=Path, action="append", required=True, help="Original recording. Repeat in order")
    cut.add_argument("--use-clip", action="append", default=[], metavar="ID", help="Selected video cutaway. Repeatable")
    cut.add_argument("--words", type=Path, action="append", default=[], help="Word JSON per recording, or - for local transcription")
    cut.add_argument("--talking-head", action="store_true")
    cut.add_argument("--short-captions", action="store_true", help="Create short captions for a talking-head assembly")
    cut.add_argument("--hook", help="Opening title with --short-captions")
    cut.add_argument("--rapid-opening", action="store_true")
    cut.add_argument("--intimate", action="store_true")
    cut.add_argument("--trim-fillers", action="store_true")
