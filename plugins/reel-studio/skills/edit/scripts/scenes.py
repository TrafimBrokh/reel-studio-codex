"""Find shot boundaries, readable text, spoken phrases and similar frames offline."""
import argparse
import array
import base64
from bisect import bisect_left, bisect_right
import importlib.util
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import describe
import shot_actions
import transcribe
from captions import FPS, read_srt
from reel import local, probe, run

SCRIPT = Path(__file__).resolve()
# Search common English Vision identifiers with Russian terms and familiar synonyms.
ALIASES = """
people person human adult люди человек
face portrait лицо лица портрет
talking speaking говорит разговаривает
walking walks идет ходит
running runs бежит бег
dancing dances танцует танцы
typing печатает
lifting поднимает
eating ест
drinking пьет
chopping режет нарезает
scrolling листает
stirring stirs мешает перемешивает
waving waves машет
pointing points показывает указывает
opening opens открывает
closing closes закрывает
holding holds держит
dropping drops роняет
writing writes пишет
reading reads читает
pouring pours наливает льет
smiling smiles улыбается
placing puts ставит кладет
door дверь
hand hands руку руками рука руки
brighter светлеет
darker темнеет
left влево
right вправо
sport sports fitness athletics спорт фитнес
workout fitness gym training exercise тренировка тренировки тренажерный зал спортзал
dumbbell dumbbells weights гантель гантели
barbell weights штанга
yoga йога
swimming pool плавание бассейн
sneaker shoes обувь кроссовки
weight_scale весы
bicycle cycling bike велосипед
screenshot screen interface ui display экран скриншот интерфейс
document документ
phone mobile smartphone iphone смартфон телефон айфон
computer monitor laptop desktop компьютер монитор ноутбук
chart graph график диаграмма
food meal еда пища блюдо обед ужин завтрак
kitchen cooking кухня готовка
restaurant ресторан
meat steak мясо стейк
chicken курица
egg eggs яйца яйцо
fruit fruits фрукты фрукт
apple яблоко яблоки
vegetable vegetables овощи
salad салат
dessert десерт
bread хлеб
pizza пицца
hamburger burger бургер
pasta паста макароны
coffee кофе
tea чай
drink beverage напиток
water вода
cup mug кружка чашка
plate тарелка
bowl миска
bottle бутылка
dog собака
cat кошка кот
house home дом
car automobile машина автомобиль
street улица
cityscape city город
road дорога
building здание
outdoor outdoors улица природа
forest лес
mountain mountains гора горы
tree дерево
park парк
beach пляж
ocean sea океан море
sunset_sunrise sunset sunrise закат рассвет
snow снег
""".strip().splitlines()


def words(text):
    return re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))


def synonyms():
    result = {}
    for line in ALIASES:
        group = set(line.split())
        for word in group:
            result.setdefault(word, set()).update(group)
    return result


LEXICON = synonyms()


def related(term):
    """Cover common cases of Russian tags such as телефоном or тренировке."""
    group = LEXICON.get(term)
    if group:
        return group
    if re.fullmatch(r"[а-я]{5,}", term):
        base = re.sub(r"(ами|ями|ому|ою|ой|ом|ем|ах|ях|ов|ей|ам|ям|ую|юю|[аеиоуыюя])$", "", term)
        for ending in ("", "а", "я", "ь", "о", "ы", "и"):
            if base+ending in LEXICON:
                return LEXICON[base+ending]
    if term.endswith("s"):
        return LEXICON.get(term[:-1], set())
    return set()


def intervals(length, changes, max_span):
    """Keep hard cuts; partition long shots evenly to avoid tiny leftovers."""
    boundaries = [0.0]
    for cut in sorted(set(changes)):
        if cut - boundaries[-1] >= 0.22 and length - cut >= 0.22:
            boundaries.append(cut)
    boundaries.append(length)
    for start, end in zip(boundaries, boundaries[1:]):
        n = math.ceil((end-start)/max_span)
        for i in range(n):
            yield (round(start + i * (end-start)/n, 6),
                   round(start + (i+1) * (end-start)/n, 6))


def cuts(src, info, threshold):
    result = run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(src),
                  "-map", f"0:{info['index']}", "-an", "-vf",
                  f"scale=320:-2,format=rgb24,scdet=threshold={threshold}", "-f", "null", "-"])
    return [float(t) for t in re.findall(r"lavfi\.scd\.time:\s*([0-9.e+-]+)", result.stderr)]


def grab(src, info, start, end, dest):
    for at in (round((start+end)/2, 6), start):
        run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-ss", str(at), "-i", str(src),
             "-map", f"0:{info['index']}", "-frames:v", "1",
             "-vf", "scale='min(1200,iw)':'min(1200,ih)':force_original_aspect_ratio=decrease",
             "-q:v", "2", str(dest)])
        if dest.is_file() and dest.stat().st_size:
            return at
    raise ValueError(f"No frame at {start:.3f}s for {src}")


def vision(paths):
    if not shutil.which("swift") or sys.platform != "darwin":
        raise ValueError("Vision requires macOS and Swift. Pass --no-vision for frames and speech only.")
    result = subprocess.run(["swift", str(SCRIPT.with_suffix(".swift"))],
                            input=json.dumps([str(p) for p in paths]), capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"Vision failed. Retry with --no-vision for frames and speech. {result.stderr[-700:]}")
    data = json.loads(result.stdout)
    if len(data) != len(paths):
        raise ValueError("Incomplete Vision output")
    return data


def speech_ready():
    """Cheap cache discriminator and availability check, without loading Whisper."""
    model = transcribe.DATA/"models"/"base"
    return (all((model/name).is_file() for name in ("model.bin", "tokenizer.json", "config.json"))
            and ((transcribe.SPEECH/"bin/python").is_file() or
                 importlib.util.find_spec("faster_whisper") is not None))


def transcript(src, dst, language, word_path=None):
    cmd = [sys.executable, "-B", str(SCRIPT.with_name("transcribe.py")), str(src), "--srt", str(dst)]
    if word_path:
        cmd += ["--words", str(word_path)]
    if language:
        cmd += ["--language", language]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode:
        if "no timed speech detected" in result.stderr:
            return []
        raise ValueError(f"Cannot index speech in {src}. {result.stderr[-700:]}")
    return [(a/FPS, b/FPS, phrase) for a, b, phrase in read_srt(dst)]


def index_speech(src, dst, language, automatic, warnings):
    if automatic and not speech_ready():
        warnings.append(f"Speech skipped for {src.name}. Run setup-speech.sh for local Whisper.")
        return []
    word_path = dst.with_suffix(".json")
    try:
        if transcript(src, dst, language, word_path):
            return json.loads(word_path.read_text(encoding="utf-8"))
        warnings.append(f"No speech indexed for {src.name}")
    except (OSError, ValueError) as error:
        if not automatic:
            raise
        warnings.append(f"Automatic speech unavailable for {src.name}. {error}")
    return []


def attach_words(scenes, timings):
    """Each word belongs to one shot at its midpoint, retaining full source times."""
    ends = [s["end"] for s in scenes]
    for word in timings:
        if word["start"] >= ends[-1]:
            continue
        end = min(word["end"], ends[-1])
        midpoint = (word["start"] + end)/2
        scenes[bisect_right(ends, midpoint)]["words"].append(dict(word, end=end))
    for scene in scenes:
        scene["speech"] = " ".join(w["text"] for w in scene["words"])


def index(args):
    if not (0 < args.threshold <= 100 and 0.25 <= args.max_span <= 600):
        raise ValueError("Choose 0 < threshold <= 100 and 0.25 <= max-span <= 600 seconds.")
    if args.language and not (args.speech or args.auto_speech):
        raise ValueError("--language needs --speech or --auto-speech.")
    if args.ollama and args.describe == "off":
        raise ValueError("Omit --describe off for multi-frame Ollama analysis.")
    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError(f"Choose a fresh --out directory: {out}")
    sources = list(dict.fromkeys(local(p) for p in args.files))
    out.parent.mkdir(parents=True, exist_ok=True)
    scenes, samples, warnings, recordings = [], [], [], []
    if args.no_vision:
        warnings.append("Vision disabled, no Vision labels, OCR or similarity vectors.")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)/"index"
        (work/"thumbs").mkdir(parents=True)
        for i, src in enumerate(sources):
            info = probe(src)
            first = len(scenes)
            changes = cuts(src, info, args.threshold)
            for start, end in intervals(info["duration"], changes, args.max_span):
                sid = f"s{len(scenes)+1:05d}"
                thumb = f"thumbs/{sid}.jpg"
                at = grab(src, info, start, end, work/thumb)
                scenes.append(dict(id=sid, path=str(src), start=start, end=end,
                                   duration=round(end-start, 6), at=at, thumbnail=thumb,
                                   labels=[], ocr="", speech="", words=[], actions=[]))
                samples.append([work/thumb] if args.describe == "off" else
                               describe.sample(src, info, scenes[-1], work/thumb, Path(tmp)))
            if args.speech or args.auto_speech:
                if info["audio"]:
                    recordings.append((src, work/f"speech-{i+1}.srt", scenes[first:]))
                elif args.speech:
                    warnings.append(f"No audio track for {src.name}")
        rows = describe.annotate(scenes, samples, None if args.no_vision else vision,
                                 args.describe, warnings)
        if not args.no_vision:
            vectors = {}
            for s, row in zip(scenes, rows):
                s.update(labels=row["labels"], ocr=row["ocr"])
                if row["vector"]:
                    vectors[s["id"]] = [row["revision"], row["vector"]]
            if len(vectors) != len(scenes):
                warnings.append("One or more frames have no visual similarity vector.")
            (work/"vectors.json").write_text(json.dumps(vectors), encoding="utf-8")
        # Delay transcription until after Vision so desktop retries without Vision
        # never have to transcribe a recording twice.
        for src, dst, group in recordings:
            attach_words(group, index_speech(src, dst, args.language, args.auto_speech, warnings))
        if args.ollama:
            shot_actions.annotate(scenes, samples, args.ollama, warnings)
        for scene in scenes:
            scene["labels"].extend(a for a in scene["actions"] if a not in scene["labels"])
            if scene.get("description"):
                scene["labels"].append(scene["description"])
        data = {"version": 1, "scenes": scenes, "warnings": warnings}
        (work/"index.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        work.rename(out)
    for warning in warnings:
        print(warning, file=sys.stderr)
    print(out/"index.json", f"({len(scenes)} fragments)")


def rank(scenes, query, field="all", match_any=False):
    terms = set(words(query))
    if not terms:
        raise ValueError("Enter a non-empty search query.")
    hits = []
    alternatives = {term: related(term) for term in terms}
    phrase = " ".join(words(query))
    for s in scenes:
        labels = set(s["labels"]) | set(s.get("actions", []))
        fields = {"visual": labels | set(words(" ".join(labels))),
                  "ocr": set(words(s["ocr"])), "speech": set(words(s["speech"]))}
        if field == "description":
            fields[field] = set(words(s.get(field, "")))
        if field == "action":
            fields[field] = set(words(" ".join(s.get("actions", []))))
        if field != "all":
            fields = {field: fields[field]}
        matched, count, score = set(), 0, 0
        for term in terms:
            best = 0
            for key, tokens in fields.items():
                points = 3 if term in tokens else 0
                if not points and key in ("visual", "action") and alternatives[term] & tokens:
                    points = 2
                if points:
                    matched.add(key)
                    best = max(points, best)
            count += int(best > 0)
            score += best
        if count and (match_any or count == len(terms)):
            if len(terms) > 1 and any(phrase in " ".join(words(s[k])) for k in ("ocr", "speech") if k in matched):
                score += 1
            hits.append(dict(s, score=score + 0.1*(len(matched)-1), matched=sorted(matched)))
    return sorted(hits, key=lambda hit: -hit["score"])


def quote_hits(group, phrase, query, field, match_any):
    """Search one continuous source, keeping token-to-word and word-to-shot links."""
    starts = [s["start"] for s in group]
    ends = [s["end"] for s in group]
    timed = [w for s in group for w in s.get("words", [])]
    tokens, positions = [], []
    for i, word in enumerate(timed):
        if i and word["start"] - timed[i-1]["end"] > 2:
            tokens.append(None)  # Do not silently join distant utterances.
            positions.append(None)
        for token in words(word["text"]):
            tokens.append(token)
            positions.append(i)
    for i, token in enumerate(tokens):
        if token != phrase[0] or tokens[i:i+len(phrase)] != phrase:
            continue
        matched_words = timed[positions[i]:positions[i+len(phrase)-1]+1]
        start, end = matched_words[0]["start"], matched_words[-1]["end"]
        if end <= start:
            continue
        context = group[bisect_right(ends, start):bisect_left(starts, end)]
        if not context:
            continue
        # A visual condition must be satisfied by one of the overlapping shots.
        candidates = rank(context, query, field, match_any) if query else context
        if not candidates:
            continue
        best = candidates[0]
        visual = [{k: s[k] for k in ("id", "start", "end", "at", "thumbnail", "labels", "ocr",
                                      "description", "actions") if k in s} for s in context]
        yield dict(best, start=start, end=end, duration=round(end-start, 6), words=matched_words,
                   speech=" ".join(w["text"] for w in matched_words), context=visual,
                   scene_ids=[s["id"] for s in context], score=best.get("score", 0) + len(phrase)*3,
                   matched=sorted({"speech", *best.get("matched", [])}))


def quotes(scenes, quote, query=None, field="all", match_any=False):
    """Return exact spoken ranges, including phrases that cross scene boundaries."""
    phrase = words(quote)
    if not phrase:
        raise ValueError("Enter a non-empty quote.")
    hits, group = [], []
    for scene in scenes:
        if group and (group[-1]["path"] != scene["path"] or group[-1]["end"] != scene["start"]):
            hits.extend(quote_hits(group, phrase, query, field, match_any))
            group = []
        group.append(scene)
    hits.extend(quote_hits(group, phrase, query, field, match_any))
    return sorted(hits, key=lambda hit: -hit["score"])


def vector(encoded):
    values = array.array("f", base64.b64decode(encoded, validate=True))
    if sys.byteorder == "big":
        values.byteswap()
    norm = math.sqrt(sum(x*x for x in values))
    if norm <= 0 or not math.isfinite(norm):
        raise ValueError("Invalid visual features.")
    return [x/norm for x in values]


def similar(folder, scenes, query):
    file = folder/"vectors.json"
    if not file.is_file():
        raise ValueError("Re-index with Vision to enable visual similarity search.")
    data = json.loads(file.read_text(encoding="utf-8"))
    if query in data:
        revision, encoded = data[query]
    else:
        sample = vision([local(query)])[0]
        revision, encoded = sample["revision"], sample["vector"]
    ref = vector(encoded)
    hits = []
    for s in scenes:
        sid = s["id"]
        if sid == query or sid not in data:
            continue
        version, encoded = data[sid]
        v = vector(encoded)
        if revision != version or len(v) != len(ref):
            raise ValueError("Incompatible Vision versions. Rebuild the index on this Mac.")
        score = sum(a*b for a, b in zip(ref, v))
        hits.append(dict(s, score=round(score, 5), matched=["similarity"]))
    return sorted(hits, key=lambda hit: -hit["score"])


def search(args):
    folder = args.directory.expanduser().resolve()
    file = folder/"index.json" if folder.is_dir() else folder
    data = json.loads(file.read_text(encoding="utf-8"))
    if data["version"] != 1:
        raise ValueError("Unsupported scene index version.")
    if args.limit < 1:
        raise ValueError("Choose a positive --limit.")
    if args.similar:
        if args.query or args.field != "all" or args.any or args.quote is not None:
            raise ValueError("Use --similar alone, without a text query or text filters.")
        hits = similar(file.parent, data["scenes"], args.similar)
    elif args.quote is not None:
        if not any(s.get("words") for s in data["scenes"]):
            print("No word timings. Re-index a recording with --speech.", file=sys.stderr)
        hits = quotes(data["scenes"], args.quote, args.query, args.field, args.any)
    else:
        hits = rank(data["scenes"], args.query or "", args.field, args.any)
    hits = hits[:args.limit]
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        for s in hits:
            print(f"{s['id']}  {s['path']}  [{s['start']:.3f}–{s['end']:.3f}s]  {', '.join(s['matched'])}")
            labels = [label for label in s["labels"] if label != s.get("description")]
            print(f"  {file.parent/s['thumbnail']}  {' '.join(labels)}")
            for key in ("description", "ocr", "speech"):
                if s.get(key):
                    print(f"  {key}  {s[key]}")
            for other in s.get("context", []):
                if other["id"] != s["id"]:
                    print(f"  {other['id']}  {file.parent/other['thumbnail']}  {' '.join(other['labels'])}")
        if not hits:
            print("No matching fragments.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    p = modes.add_parser("index")
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--threshold", type=float, default=7, help="scdet score for hard cuts (0–100)")
    p.add_argument("--max-span", type=float, default=3, help="Maximum seconds per sampled fragment")
    speech = p.add_mutually_exclusive_group()
    speech.add_argument("--speech", action="store_true", help="Run local Whisper on each recording with audio")
    speech.add_argument("--auto-speech", action="store_true", help="Try installed Whisper, keep shots on failure")
    p.add_argument("--ollama", metavar="MODEL", help="Also infer actions with an installed local vision model")
    p.add_argument("--language", help="Optional spoken language code, e.g. en or ru")
    p.add_argument("--no-vision", action="store_true", help="Skip Apple Vision labels, OCR and similarity vectors")
    p.add_argument("--describe", choices=("auto", "basic", "clip", "off"), default="auto",
                   help="Describe shots with local CLIP if available, skip CLIP, require it, or skip descriptions")
    p.set_defaults(func=index)
    p = modes.add_parser("search")
    p.add_argument("directory", type=Path)
    p.add_argument("query", nargs="?")
    p.add_argument("--quote", help="Locate consecutive spoken words and optionally filter by a shot query")
    p.add_argument("--field", choices=("all", "visual", "action", "description", "ocr", "speech"), default="all")
    p.add_argument("--any", action="store_true", help="Accept partial token matches")
    p.add_argument("--similar", metavar="ID_OR_IMAGE", help="Rank by image similarity instead of words")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=search)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
