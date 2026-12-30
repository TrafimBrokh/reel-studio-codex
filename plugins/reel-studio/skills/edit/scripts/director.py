"""Plan an editable Reel Studio v2 cut from a brief and explicitly supplied files."""
import argparse
import http.client
import json
import os
import re
from pathlib import Path

from captions import read_srt
from project import FRAME_RATES, OPTIONS, frames, media_info, portable, validate
from reel import local

SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
LIMITS = {"seconds": (.05, 1800), "shotSeconds": (.2, 60), "speed": (.25, 4),
          "sourceVolume": (0, 1), "audioVolume": (0, 1)}
FLAGS = ("loop", "zoom", "fade", "fadeIn", "fadeOut", "tail", "subtitles", "audio")
LABELS = {"title": 100, "cta": 100, "captions": 1000}
CHOICES = {"aspect": list(SIZES), "effect": list(OPTIONS["effect"]),
           "fit": list(OPTIONS["fit"]), "fps": list(FRAME_RATES)}


def schema(count):
    fields = {k: dict(type="number", minimum=a, maximum=b) for k, (a, b) in LIMITS.items()}
    fields.update({k: dict(type="boolean") for k in FLAGS})
    fields.update({k: dict(type="string", minLength=1, maxLength=n) for k, n in LABELS.items()})
    fields.update({k: dict(type="integer" if k == "fps" else "string", enum=choices)
                   for k, choices in CHOICES.items()})
    fields["order"] = dict(type="array", minItems=1, maxItems=count, uniqueItems=True,
                           items=dict(type="integer", minimum=1, maximum=count))
    return dict(type="object", properties=fields, additionalProperties=False)


def check(edit, count):
    """Enforce the same constraints locally even if the model ignores the schema."""
    if not isinstance(edit, dict) or set(edit) - schema(count)["properties"].keys():
        raise ValueError("Unexpected director fields")
    for key, value in edit.items():
        if key in LIMITS:
            lo, hi = LIMITS[key]
            valid = type(value) in (float, int) and lo <= value <= hi
        elif key in FLAGS:
            valid = type(value) is bool
        elif key in LABELS:
            valid = (isinstance(value, str) and value.strip() and len(value) <= LABELS[key]
                     and value.isprintable())
        elif key in CHOICES:
            valid = type(value) is type(CHOICES[key][0]) and value in CHOICES[key]
        else:
            valid = (isinstance(value, list) and 1 <= len(value) <= count
                     and all(type(i) is int and 1 <= i <= count for i in value)
                     and len(set(value)) == len(value))
        if not valid:
            raise ValueError(f"Invalid director setting for {key}")


def ollama(model, prompt, visuals, audio_count, has_srt):
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*(?::[a-zA-Z0-9_.-]+)?", model)
            or "cloud" in model.lower() or len(model) > 128):
        raise ValueError("Use a local Ollama model name and optional tag")
    spec = schema(len(visuals))
    context = dict(visuals=[dict(index=i, kind=v["kind"], seconds=v["duration"])
                            for i, v in enumerate(visuals, 1)], audioFiles=audio_count, srt=has_srt)
    system = ("Translate the video edit brief into JSON. Omit unspecified fields. Use seconds for "
              "total runtime, shotSeconds for cut spacing, order for one-based visual selection, "
              "tail to take endings and loop only if asked to repeat footage. sourceVolume is "
              "the original camera sound, audioVolume controls separate audio. Use subtitles for "
              "the supplied SRT, captions for literal cues separated by |, title and cta for "
              "opening and closing text. Never invent dialogue.\nInputs " + json.dumps(context)
              + "\nSchema " + json.dumps(spec))
    body = dict(model=model, stream=False, format=spec, options={"temperature": 0, "num_predict": 1024},
                messages=[dict(role="system", content=system), dict(role="user", content=prompt)])
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=60)
    try:
        connection.request("POST", "/api/chat", json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read(65537)
        if response.status != 200 or len(raw) > 65536:
            raise ValueError("Local director request failed")
        result = json.loads(raw)
        if (result["done"] is not True or result.get("done_reason") == "length"
                or result["message"]["role"] != "assistant" or result["message"].get("tool_calls")):
            raise ValueError("Incomplete or unexpected local model response")
        return json.loads(result["message"]["content"])
    except (OSError, http.client.HTTPException, KeyError, TypeError, AttributeError,
            RecursionError, json.JSONDecodeError) as error:
        raise ValueError("Cannot read an edit from local Ollama") from error
    finally:
        connection.close()


NUMBER = r"[+-]?\d+(?:[.,]\d+)?"
TIME = rf"({NUMBER})\s*[-–]?\s*(s|secs?|seconds?|с|сек|секунд[а-яё]*|m|min(?:ute)?s?|мин(?:ут[а-яё]*)?)\b"
CAPTION = r"captions?|subtitles?|субтитр\w*"
AUDIO = r"music|soundtrack|музык\w*|саундтрек\w*"


EDGE_FADES = {
    "fadeIn": r"fade[-\s]+in|плавн\w*\s+появлени\w*",
    "fadeOut": r"fade[-\s]+out|плавн\w*\s+(?:исчезновени\w*|затухани\w*)",
}


def apply_fades(clips, edit):
    for field, clip in (("fadeIn", clips[0]), ("fadeOut", clips[-1])):
        if edit.get(field, edit.get("fade")):
            clip[field] = min(.35, clip["duration"]/2)


def parse(prompt, count):
    """Keep quoted copy out of control matching, including numbers and negations."""
    edit = {}

    def copy(match):
        label = match.group(1).lower()
        field = ("captions" if re.fullmatch(CAPTION, label) else
                 "cta" if re.fullmatch(r"cta|outro|end card|финал\w*|призыв\w*", label) else "title")
        if field in edit:
            raise ValueError(f"Supply a single {field} field")
        edit[field] = match.group(2)[1:-1].strip()
        return " "

    labels = rf"{CAPTION}|cta|outro|end card|финал\w*|призыв\w*|title|hook|intro|заголов\w*|надпис\w*|текст\w*|хук|титр\w*"
    clean = re.sub(rf"""\b({labels})\s*[:=]?\s*("[^"]*"|«[^»]*»|“[^”]*”|'[^']*')""", copy, prompt, flags=re.I)
    clean = " ".join(clean.lower().replace("ё", "е").split())

    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", clean)

    def negated(pattern):
        return has(rf"(?:no|without|без|не) (?:{pattern})")

    order = has(r"(?:order|порядок)\s*[:=]?\s*(\d+(?:\s*[,>→]\s*\d+(?!\w|\.\d|\s*[:%]|"
                r"\s+(?:s|secs?|seconds?|minutes?|сек\w*|мин\w*|fps|к/с)\b))*)")
    if order:
        edit["order"] = list(map(int, re.findall(r"\d+", order[1])))
        clean = clean[:order.start()] + " " + clean[order.end():]
    elif has(r"reverse order|обратн\w* порядк\w*|наоборот"):
        edit["order"] = list(range(count, 0, -1))
    aspect = has(r"(9\s*:\s*16|16\s*:\s*9|4\s*:\s*5|1\s*:\s*1)")
    if aspect:
        edit["aspect"] = aspect[1].replace(" ", "")
    elif has(r"square|квадрат\w*"):
        edit["aspect"] = "1:1"
    elif has(r"landscape|horizontal|widescreen|горизонтальн\w*|широкоэкран\w*"):
        edit["aspect"] = "16:9"
    elif has(r"portrait|vertical|вертикальн\w*"):
        edit["aspect"] = "9:16"
    if has(r"full frame|no crop|contain|без обрезки|целиком"):
        edit["fit"] = "contain"
    elif has(r"fill (?:the )?frame|fit cover|crop to fill|заполни(?:ть)? кадр"):
        edit["fit"] = "cover"
    if rate := has(r"(\d+(?:[.,]\d+)?)\s*(?:fps|к/с|кадр\w* в секунду)"):
        edit["fps"] = int(rate[1])
    if speed := has(r"(\d+(?:[.,]\d+)?)\s*[xх×](?: speed)?"):
        edit["speed"] = float(speed[1].replace(",", "."))

    for match in re.finditer(r"(?<![\w.])" + TIME, clean):
        seconds = float(match[1].replace(",", ".")) * (60 if match[2].startswith(("m", "м")) else 1)
        prefix = clean[:match.start()].rstrip()
        each = (re.search(r"\b(every|each|по|кажды\w*|через)$", prefix)
                or re.match(r"\s*(shots?|cuts?|clips|each|на кадр)\b", clean[match.end():]))
        edit["shotSeconds" if each else "seconds"] = seconds
        if re.search(r"\b(last|последн\w*)$", prefix):
            edit["tail"] = True
    if has(r"fast|quick|energetic|динамич\w*|быстр\w*"):
        edit.setdefault("shotSeconds", 1)
    elif has(r"calm|slow cuts|спокойн\w*|размеренн\w*"):
        edit.setdefault("shotSeconds", 4)

    for effect, pattern in [("mono", r"monochrome|black and white|b&w|ч/б|черно[- ]бел\w*"),
                            ("warm", r"warm|тепл\w*"), ("cool", r"cool|холодн\w*"),
                            ("vivid", r"vivid|ярк\w*|насыщенн\w*"), ("blur", r"blur|размыт\w*")]:
        if has(pattern) and not negated(pattern):
            edit["effect"] = effect
            break
    for key, pattern in EDGE_FADES.items():
        if has(pattern):
            edit[key] = not negated(pattern)
            clean = re.sub(rf"\b(?:no |without |без |не )?(?:{pattern})\b", " ", clean)
    for key, pattern in [("zoom", r"zoom|push in|зум\w*|приближен\w*"),
                         ("loop", r"loop|repeat|зацикли\w*|повтор\w*"),
                         ("fade", r"fades?|затухан\w*|затемнен\w*|фейд\w*"),
                         ("audio", AUDIO), ("subtitles", CAPTION)]:
        if has(pattern):
            edit[key] = not negated(pattern)
    for key, pattern in [("sourceVolume", r"source|original|оригинал\w*|исходн\w* звук\w*"),
                         ("audioVolume", AUDIO)]:
        level = re.search(rf"\b(?:{pattern})\s*(?:volume|at|на|громкост\w*)?\s*[:=]?\s*(\d+)\s*%", clean)
        if level:
            edit[key] = int(level[1])/100
    if has(r"mute (?:original|source|video)|без (?:исходного|оригинального) звука|убери звук видео"):
        edit["sourceVolume"] = 0
    elif has(r"mute|muted|silent|no sound|without sound|no audio|без звука|отключи звук|выключи звук"):
        edit.update(sourceVolume=0, audio=False)
    return edit


def balanced(total, capacities):
    """Split whole frames equally, redistributing time from shorter sources."""
    if total < len(capacities):
        raise ValueError("Allow at least one frame per selected visual")
    result = [0] * len(capacities)
    for remaining, i in enumerate(sorted(range(len(capacities)), key=capacities.__getitem__)):
        slots = len(capacities) - remaining
        result[i] = min(capacities[i], (total + slots - 1) // slots)
        total -= result[i]
    return result


def sequence(sources, edit, fps):
    """Yield (visual, output frame count, source offset) in cut order."""
    def ticks(seconds):
        return round(frames(seconds, fps) * fps)

    speed = edit.get("speed", 1)
    interval = edit.get("shotSeconds", 0)
    step = ticks(interval)
    lengths = [ticks(v["duration"] / speed) if v["kind"] == "video"
               else step or 3 * fps for v in sources]
    if min(lengths) < 1:
        raise ValueError("A visual is shorter than one frame at the chosen speed")
    natural = [min(n, step) if step else n for n in lengths]
    total = ticks(edit["seconds"]) if "seconds" in edit else min(sum(natural), 60 * fps)
    if total < len(sources):
        raise ValueError("Allow at least one frame per selected visual")
    capacities = [total if v["kind"] == "image" else n for v, n in zip(sources, lengths)]
    if total > sum(capacities) and not edit.get("loop"):
        raise ValueError("Add footage, shorten the brief or explicitly request a loop")
    while total:
        remaining = min(total, sum(capacities))
        total -= remaining
        paced = step and remaining >= ticks(interval * len(sources))
        if "seconds" not in edit and remaining == sum(natural):
            budget = natural[:]
            paced = False
        elif not paced:
            budget = balanced(remaining, capacities) if remaining >= len(sources) else capacities[:]
        else:
            budget = capacities[:]
        cuts = []
        visits = [0] * len(sources)
        used = [0] * len(sources)
        while remaining:
            for i, available in enumerate(budget):
                if not available or not remaining:
                    continue
                # Snap each boundary, avoiding drift and a tiny extra cut at 25 fps.
                index = len(cuts)
                limit = ticks((index+1)*interval) - ticks(index*interval) if paced else available
                count = min(available, remaining, limit)
                cuts.append((i, count, used[i], visits[i]))
                visits[i] += 1
                used[i] += count
                budget[i] -= count
                remaining -= count
                if len(cuts) > 512:
                    raise ValueError("Use longer shots or a shorter edit")
        for i, count, before, visit in cuts:
            # A requested ending stays contiguous even when split into paced shots.
            skip = lengths[i] - used[i]
            if edit.get("tail"):
                before += skip
            elif paced and visits[i] > 1:
                before += round(skip * visit / (visits[i] - 1))
            offset = before * speed / fps if sources[i]["kind"] == "video" else 0
            yield sources[i], count, offset


def cues(edit, srt, total, fps):
    if edit.get("subtitles") is False:
        return
    if "captions" in edit:
        lines = [text.strip() for text in edit["captions"].split("|")]
        if not all(lines) or len(lines) > total:
            raise ValueError("Supply non-empty cues with at least one frame each")
        for i, line in enumerate(lines):
            yield i*total//len(lines), (i+1)*total//len(lines), line
    elif srt:
        previous, included = 0, False
        for start, stop, text in read_srt(srt, fps):
            if start < previous:
                raise ValueError("Use ordered SRT cues without overlap")
            previous = stop
            if start < total:
                included = True
                yield start, min(stop, total), text
        if not included:
            raise ValueError("No subtitles in the requested timeline")
    elif edit.get("subtitles"):
        raise ValueError("Supply an output-timed SRT or quoted captions")


def channel_options(parser):
    parser.add_argument("--channel", help="Opt into this channel's approved director presets")
    parser.add_argument("--memory-library", type=Path, help="Local director memory directory")


def channel_edit(edit, channel, memory_library):
    if channel is None:
        if memory_library is not None:
            raise ValueError("--memory-library requires --channel")
        return edit
    from director_memory import apply_defaults, recall
    return apply_defaults(edit, recall(channel, "edit", memory_library))


def plan(prompt: str, media: list[Path], *, model=None, channel=None, memory_library=None) -> dict:
    """Return a checked timeline with absolute paths. model='' always stays offline."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000 or "\0" in prompt:
        raise ValueError("Supply a brief of 1 to 8000 characters")
    if not 1 <= len(media) <= 200:
        raise ValueError("Supply 1 to 200 media files")
    visuals, audio, srt = [], [], None
    for item in media:
        path = local(item)
        if path.suffix.lower() == ".srt":
            if srt or path.stat().st_size > 1024 * 1024:
                raise ValueError("Use one UTF-8 subtitle file of up to 1 MiB")
            srt = path
            continue
        source = dict(media_info(path), path=str(path))
        (audio if source["kind"] == "audio" else visuals).append(source)
    if not visuals:
        raise ValueError("Supply at least one image or video")
    if model is None:
        model = os.environ.get("REEL_DIRECTOR_MODEL", "")
    edit = (ollama(model, prompt, visuals, len(audio), bool(srt)) if model
            else parse(prompt, len(visuals)))
    check(edit, len(visuals))
    edit = channel_edit(edit, channel, memory_library)
    if "order" in edit:
        visuals = [visuals[i-1] for i in edit["order"]]
    fps = edit.get("fps", 30)
    width, height = SIZES[edit.get("aspect", "9:16")]
    clips, total = [], 0
    for i, (source, count, offset) in enumerate(sequence(visuals, edit, fps), 1):
        if i > 512:
            raise ValueError("Use at most 512 clips")
        clip = dict(id=f"shot-{i}", track=0, kind=source["kind"], path=source["path"],
                    at=total/fps, duration=count/fps, fit=edit.get("fit", "cover"),
                    effect=edit.get("effect", "none"))
        if source["kind"] == "video":
            clip.update(offset=offset, speed=edit.get("speed", 1), volume=edit.get("sourceVolume", 1))
        if edit.get("zoom"):
            clip["keyframes"] = [dict(t=count/fps, scale=1.1)]
        clips.append(clip)
        total += count
    apply_fades(clips, edit)

    if edit.get("audio", True) and edit.get("audioVolume", 1) > 0:
        if not audio and (edit.get("audio") or "audioVolume" in edit):
            raise ValueError("Supply an audio file for the soundtrack")
        position = 0
        for i, source in enumerate(audio, 1):
            count = min(total - position, round(source["duration"] * fps))
            if count <= 0:
                break
            clips.append(dict(id=f"audio-{i}", track=1, kind="audio", path=source["path"],
                              at=position/fps, duration=count/fps, volume=edit.get("audioVolume", .25),
                              fadeOut=min(.25, count/fps/2)))
            position += count

    size = min(width, height)
    span = min(round(2.5 * fps), total // (2 if "title" in edit and "cta" in edit else 1))
    for key in ("title", "cta"):
        if key in edit:
            clips.append(dict(id=key, track=2, kind="text", text=edit[key], y=.26,
                              at=0 if key == "title" else (total-span)/fps,
                              duration=span/fps, fontSize=round(size*.075)))
    for i, (start, end, text) in enumerate(cues(edit, srt, total, fps), 1):
        clips.append(dict(id=f"caption-{i}", track=3, kind="text", text=text, caption=True,
                          at=start/fps, duration=(end-start)/fps, y=.73, fontSize=round(size*.055)))
        if len(clips) > 512:
            break
    if len(clips) > 512:
        raise ValueError("Use at most 512 clips including titles and captions")
    project = dict(version=2, name="Director cut", width=width, height=height, fps=fps, clips=clips)
    validate(project, Path.cwd())
    return project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path, nargs="+")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--offline", action="store_true", help="Ignore REEL_DIRECTOR_MODEL")
    channel_options(parser)
    parser.add_argument("-o", "--out", required=True, type=Path, help="New .json project")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".json":
        parser.error("Choose a new .json project filename")
    try:
        project = plan(args.prompt, args.media, model="" if args.offline else None,
                       channel=args.channel, memory_library=args.memory_library)
        data = json.dumps(portable(project, args.out.parent), ensure_ascii=False, indent=2, allow_nan=False)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            file.write(data + "\n")
        print(args.out.resolve())
    except (OSError, KeyError, ValueError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
