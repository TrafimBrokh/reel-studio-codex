"""Generate searchable, offline shot descriptions for scenes.py index."""
import colorsys
from collections import Counter
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from typing import NamedTuple

# A closed vocabulary deliberately lets the classifier abstain. Neutral subjects
# compete with actions so that a cup alone need not imply drinking or pouring.
ACTIONS = (
    "someone talking to the camera", "someone waving a hand", "someone laughing",
    "someone pointing at a screen", "someone answering a phone call",
    "someone taking a selfie", "someone typing on a keyboard",
    "someone scrolling on a phone", "someone writing on paper", "someone reading a book",
    "someone lifting weights", "someone doing push-ups", "someone doing squats",
    "someone practicing yoga", "someone stretching", "someone dancing",
    "someone walking", "someone running", "someone swimming", "someone skiing",
    "someone riding a bicycle", "someone driving a car", "someone playing soccer",
    "someone putting on shoes", "someone taking off shoes", "someone opening a door",
    "someone playing guitar", "someone playing piano", "someone hugging another person",
    "someone chopping vegetables", "someone cooking in a pan", "someone stirring a bowl",
    "someone pouring a drink", "someone drinking from a cup", "someone eating food",
    "a dog running", "a cat playing", "a car on the move", "waves breaking on a beach",
)
SUBJECTS = (
    "a portrait", "a group of people", "a hand", "a mobile phone", "a computer screen",
    "a document", "a book", "a pair of shoes", "a gym", "a sporting event", "a car",
    "a kitchen", "a meal on a plate", "a cup", "a bottle", "a dog", "a cat",
    "a room", "a city street", "a mountain landscape", "a forest", "a beach",
    "an illustration", "a title card", "a solid color", "a test pattern with color bars",
)
VISION_ACTIONS = {"running", "swimming", "skiing", "surfing", "walking", "climbing",
                  "dancing", "cooking", "cycling", "hiking", "skating", "fishing"}


def choose(scores):
    """Require the same prompt to win clearly on at least two sampled frames."""
    prompts = ACTIONS + SUBJECTS
    votes = Counter()
    for frame in scores:
        best, second = sorted(range(len(frame)), key=frame.__getitem__, reverse=True)[:2]
        if frame[best] >= .25 and frame[best] - frame[second] >= .01:
            votes[prompts[best]] += 1
    return next((phrase for phrase, count in votes.items() if count >= 2), "")


def classify(groups):
    import numpy as np
    import semantic

    semantic.models()  # Verification only. Installation is always explicit.
    if not groups:
        return []
    text = semantic.text_encoder()
    bank = np.array([semantic.unit(text("a photo of " + phrase)) for phrase in ACTIONS + SUBJECTS])
    image = semantic.image_encoder()
    return [choose([bank @ semantic.unit(image(path)) for path in group]) for group in groups]


def predictions(groups, mode, warnings):
    import semantic

    empty = [""] * len(groups)
    if mode == "basic":
        return empty
    if mode == "auto" and not semantic.MODEL.is_dir():
        warnings.append("Using basic descriptions. Run semantic.py setup to enable local CLIP.")
        return empty

    # Run the batch in one process, isolating the optional ONNX runtime from
    # the editor and allowing use of the separate speech environment.
    py = sys.executable
    flags = []
    if not all(importlib.util.find_spec(m) for m in ("numpy", "onnxruntime", "tokenizers")):
        py = str(semantic.DATA/"speech/bin/python")
        flags = ["-I"]
    try:
        job = subprocess.run([py, *flags, "-B", str(Path(__file__).resolve()), "--classify"],
                             input=json.dumps(groups, default=str), capture_output=True, text=True)
        if job.returncode:
            raise ValueError(job.stderr.strip().split("\n")[-1] or "CLIP worker failed")
        result = json.loads(job.stdout)
        if len(result) != len(groups):
            raise ValueError("Incomplete CLIP output")
        return result
    except (OSError, ValueError) as error:
        if mode == "clip":
            raise ValueError(f"Local CLIP required. See semantic.py setup. {error}") from error
        warnings.append(f"Using basic descriptions because local CLIP was unavailable. {error}")
        return empty


def sample(src, info, scene, middle, folder):
    """Add two temporary samples well inside this interval, never across a cut."""
    duration = scene["duration"]
    if duration < .2:
        return [middle]
    paths = []
    for i, fraction in enumerate((.18, .82)):
        at = scene["start"] + duration*fraction
        target = folder/f"{scene['id']}-{i}.jpg"
        job = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-ss", f"{at:.6f}", "-i", str(src),
            "-t", f"{scene['end']-at:.6f}", "-map", f"0:{info['index']}", "-frames:v", "1",
            "-vf", "scale='min(512,iw)':'min(512,ih)':force_original_aspect_ratio=decrease",
            "-q:v", "2", str(target)
        ], capture_output=True)
        if job.returncode or not target.is_file() or not target.stat().st_size:
            return [middle]
        paths.append(target)
    return [paths[0], middle, paths[1]]


def color(frame):
    names = ("red", "orange", "yellow", "green", "green", "green", "cyan",
             "blue", "blue", "purple", "magenta", "pink")
    pixels = Counter()
    for count, rgb in frame.getcolors(frame.width * frame.height):
        hue, sat, value = colorsys.rgb_to_hsv(*rgb)
        if value < 32:
            name = "black"
        elif sat < .17:
            name = "white" if value > 218 else "gray"
        else:
            name = names[round(hue*12) % 12]
        pixels[name] += count
    dominant, count = pixels.most_common(1)[0]
    return dominant if count >= frame.width * frame.height * .55 else ""


def shift(first, second):
    """Estimate a dominant translation from the shared interior of two 48x36 frames."""
    from PIL import ImageChops

    center = first.crop((6, 5, 42, 31))

    def residual(dx, dy):
        area = second.crop((6+dx, 5+dy, 42+dx, 31+dy))
        return sum(ImageChops.difference(center, area).tobytes())

    baseline = residual(0, 0)
    if baseline < center.width * center.height * 3:
        return ""
    error, _, dx, dy = min((residual(x, y), abs(x)+abs(y), x, y)
                           for x in range(-6, 7) for y in range(-5, 6))
    if error > .60 * baseline:
        return ""
    if abs(dx) > 2 * abs(dy):
        return "right" if dx > 0 else "left"
    if abs(dy) > 2 * abs(dx):
        return "down" if dy > 0 else "up"
    return ""


class Observation(NamedTuple):
    text: str
    changed: bool
    flat: bool
    action: str = ""


def motion(paths):
    """Separate large visual changes from stable shots without inferring their cause."""
    from PIL import Image, ImageChops, ImageStat

    frames = []
    for path in paths:
        with Image.open(path) as image:
            frames.append(image.convert("RGB").resize((48, 36)))
    colors = [color(frame) for frame in frames]
    grayscale = [frame.convert("L") for frame in frames]
    light = [ImageStat.Stat(frame).mean[0] for frame in grayscale]
    flat = all(max(ImageStat.Stat(frame).stddev) < 3 for frame in frames)
    change = max((sum(ImageStat.Stat(ImageChops.difference(a, b)).mean)/3
                  for a, b in zip(frames, frames[1:])), default=0)
    notes = []
    if colors[0] and colors[-1] and colors[0] != colors[-1]:
        notes.append(f"The dominant color changes from {colors[0]} to {colors[-1]}.")
    elif colors[0] and len(set(colors)) == 1:
        notes.append(f"The frame is mostly {colors[0]}.")
    direction = ""
    if len(frames) == 3 and not flat:
        direction = shift(grayscale[0], grayscale[1])
        if direction and direction != shift(grayscale[1], grayscale[2]):
            direction = ""
    action = ""
    if len(frames) == 1:
        if not notes:
            tone = "dark" if light[0] < 80 else "bright" if light[0] > 170 else "mid-tone"
            notes.append(f"The sampled frame has a {tone} overall appearance.")
    elif direction:
        action = f"Visible features move {direction} across the frame."
    elif light[-1] - light[0] > 40:
        action = "The image gets brighter."
    elif light[0] - light[-1] > 40:
        action = "The image gets darker."
    elif change < 4:
        notes.append("The shot appears nearly still.")
    elif change < 22:
        notes.append("Small changes are visible between frames.")
    else:
        notes.append("The image changes substantially between frames.")
    if action:
        notes.append(action)
    return Observation(" ".join(notes), change >= 22 and not direction and not flat, flat, action)


def subject(labels):
    for label in labels:
        name = label.replace("_", " ").strip().lower()
        if name in {"indoor", "outdoor", "indoors", "outdoors", "adult", "human"} or not name:
            continue
        if name in {"people", "person", "face"}:
            return "a person"
        if name in VISION_ACTIONS:
            return "someone " + name
        if name.endswith("s") or name in {"food", "water", "coffee", "snow", "grass", "sky",
                                          "bread", "rice", "fruit", "text", "nature", "clothing"}:
            return name
        return ("an " if name[0] in "aeiou" else "a ") + name
    return ""


def compose(row, visual_change, prediction, edges=None):
    labels = row.get("labels", [])
    middle = subject(labels)
    parts = []
    if edges:
        before, after = [subject(item["labels"]) for item in edges]
        if before and after and before != after:
            parts.append(f"The shot may shift from {before} to {after}.")
    if prediction and prediction != "a solid color":
        parts.append(f"The shot may show {prediction}.")
    elif middle and not parts:
        parts.append(f"The shot may show {middle}.")
    if "face" in labels and middle != "a person" and not prediction.startswith("someone"):
        parts.append("A face is visible.")
    if row.get("ocr"):
        parts.append("Text appears on screen.")
    parts.append(visual_change)
    return " ".join(parts)


def annotate(scenes, samples, vision, mode, warnings):
    """Batch Vision once. Only request extra classifications for changing shots."""
    paths = [group[len(group)//2] for group in samples]
    if mode == "off":
        return vision(paths) if vision else []
    observations = [motion(group) for group in samples]
    extras = {}
    if vision:
        for i, observation in enumerate(observations):
            if observation.changed:
                extras[i] = len(paths)
                paths.extend([samples[i][0], samples[i][-1]])
    rows = vision(paths) if vision else []
    eligible = [i for i, observation in enumerate(observations)
                if not observation.flat and len(samples[i]) >= 2]
    guesses = predictions([samples[i] for i in eligible], mode, warnings)
    predictions_by_scene = dict(zip(eligible, guesses))
    for i, scene in enumerate(scenes):
        observation = observations[i]
        scene["actions"] = [observation.action] if observation.action else []
        if observation.flat:
            scene["description"] = observation.text
            continue
        row = rows[i] if rows else {}
        prediction = predictions_by_scene.get(i, "")
        if prediction in ACTIONS:
            scene["actions"].append(prediction)
        scene["actions"].extend(label for label in row.get("labels", []) if label in VISION_ACTIONS)
        edges = rows[extras[i]:extras[i]+2] if i in extras else None
        scene["description"] = compose(row, observation.text, prediction, edges)
    return rows[:len(scenes)]


if __name__ == "__main__":
    if sys.argv[1:] != ["--classify"]:
        sys.exit("Use scenes.py index INPUT --out NEW_DIRECTORY to describe footage.")
    # The speech environment uses isolated mode, which excludes sibling modules.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print(json.dumps(classify(json.load(sys.stdin))))
