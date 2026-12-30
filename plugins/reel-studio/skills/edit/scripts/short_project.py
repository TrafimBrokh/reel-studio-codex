"""Non-destructive v2 project copies for the short-form finishing tools."""
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import tempfile

from project import validate
from reel import local
from visual_repair import _relink


def _fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate JSON fields make the edit ambiguous")
    return row


def read_json(path):
    return json.loads(local(path).read_text(encoding="utf-8"), object_pairs_hook=_fields)


def free_track(project, above=-1):
    used = {c["track"] for c in project["clips"]}
    used.update(int(k) for k in project.get("trackSettings", {}))
    for track in range(above + 1, 32):
        if track not in used:
            return track
    raise ValueError("Free an unconfigured track above the existing layers")


@contextmanager
def project_copy(project, out):
    """Keep unknown editor fields intact and rebase known links on a fresh sibling."""
    target = Path(out).expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError("Choose a new output directory")
    target = target.resolve()
    source = local(project)
    raw = read_json(source)
    parsed = validate(raw, source.parent)
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=target.parent, prefix=".short-"))
    try:
        _relink(raw, source.parent, stage)
        yield raw, parsed, stage
        with (stage / "project.json").open("x", encoding="utf-8") as file:
            json.dump(raw, file, ensure_ascii=False, allow_nan=False, indent=2)
            file.write("\n")
        if target.exists() or target.is_symlink():
            raise FileExistsError("Choose a new output directory")
        stage.rename(target)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
