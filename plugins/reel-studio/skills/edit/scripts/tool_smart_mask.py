"""Studio actions for an approved timeline video. The client never supplies file names."""
import base64
import copy
import io
from pathlib import Path
import secrets
import tempfile

from PIL import Image

from reel import run
from smart_mask import prepare, render
from vision_stream import decode


def thumbnail(path):
    with Image.open(path) as image:
        image.thumbnail((1024, 1024))
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
    return {"image": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")}


def handle(session, data):
    project = copy.deepcopy(data["project"])
    checked = session.check(project)
    target = next((c for c in checked["clips"] if c["id"] == data["id"]), None)
    if not target or target["kind"] != "video":
        raise ValueError("Выберите видеоклип на таймлайне")
    source = target["path"]
    fps, offset = checked["fps"], target["offset"]
    duration = target["duration"] * target["speed"]
    action = data["action"]
    if action in ("frame", "preview"):
        with tempfile.TemporaryDirectory(dir=session.cache) as tmp:
            image = Path(tmp)/"frame.png"
            if action == "frame":
                clip, _ = prepare(source, offset, duration, fps)
                clip["duration"] = 1/fps
                run(decode(clip, fps) + ["-pix_fmt", "rgba", "-update", "1", str(image)])
            else:
                render(source, image, data.get("point"), offset, duration, fps, cache=session.cache)
            return thumbnail(image)
    if action != "apply":
        raise ValueError("Unknown Smart Mask action")
    output = session.storage/("smart-mask-" + secrets.token_hex(8) + ".mov")
    render(source, output, data.get("point"), offset, duration, fps, cache=session.cache)
    raw = next(c for c in project["clips"] if c["id"] == target["id"])
    raw.update(path=session.relative(output), offset=0)
    with session.lock:
        session.add(raw["path"])
        session.check(project)
    return {"project": project}
