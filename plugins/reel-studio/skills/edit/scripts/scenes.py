"""Find shot boundaries, readable text, spoken phrases and similar frames offline."""
import argparse
import array
import base64
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import describe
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
pouring наливает
eating ест
drinking пьет
chopping режет нарезает
scrolling листает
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


def transcript(src, dst, language):
    cmd = [sys.executable, "-B", str(SCRIPT.with_name("transcribe.py")), str(src), "--srt", str(dst)]
    if language:
        cmd += ["--language", language]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode:
        if "no timed speech detected" in result.stderr:
            return []
        raise ValueError(f"Cannot index speech in {src}. {result.stderr[-700:]}")
    return [(a/FPS, b/FPS, phrase) for a, b, phrase in read_srt(dst)]


def index(args):
    if not (0 < args.threshold <= 100 and 0.25 <= args.max_span <= 600):
        raise ValueError("Choose 0 < threshold <= 100 and 0.25 <= max-span <= 600 seconds.")
    if args.language and not args.speech:
        raise ValueError("--language needs --speech.")
    out = args.out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError(f"Choose a fresh --out directory: {out}")
    sources = list(dict.fromkeys(local(p) for p in args.files))
    out.parent.mkdir(parents=True, exist_ok=True)
    scenes, samples, warnings = [], [], []
    if args.no_vision:
        warnings.append("Vision disabled, no Vision labels, OCR or similarity vectors.")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)/"index"
        (work/"thumbs").mkdir(parents=True)
        for i, src in enumerate(sources):
            info = probe(src)
            cues = []
            if args.speech:
                if info["audio"]:
                    cues = transcript(src, work/f"speech-{i+1}.srt", args.language)
                if not cues:
                    warnings.append(f"No speech indexed for {src.name}")
            changes = cuts(src, info, args.threshold)
            for start, end in intervals(info["duration"], changes, args.max_span):
                sid = f"s{len(scenes)+1:05d}"
                thumb = f"thumbs/{sid}.jpg"
                at = grab(src, info, start, end, work/thumb)
                text = " ".join(line for a, b, line in cues if start <= (a+b)/2 < end)
                scenes.append(dict(id=sid, path=str(src), start=start, end=end,
                                   duration=round(end-start, 6), at=at, thumbnail=thumb,
                                   labels=[], ocr="", speech=text))
                samples.append([work/thumb] if args.describe == "off" else
                               describe.sample(src, info, scenes[-1], work/thumb, Path(tmp)))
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
        for scene in scenes:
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
        labels = set(s["labels"])
        fields = {"visual": labels | set(words(" ".join(labels))),
                  "ocr": set(words(s["ocr"])), "speech": set(words(s["speech"]))}
        if field == "description":
            fields[field] = set(words(s.get(field, "")))
        if field != "all":
            fields = {field: fields[field]}
        matched, count, score = set(), 0, 0
        for term in terms:
            best = 0
            for key, tokens in fields.items():
                points = 3 if term in tokens else 0
                if not points and key == "visual" and alternatives[term] & tokens:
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
        if args.query or args.field != "all" or args.any:
            raise ValueError("Use --similar alone, without a text query or text filters.")
        hits = similar(file.parent, data["scenes"], args.similar)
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
    p.add_argument("--speech", action="store_true", help="Run local Whisper on each recording with audio")
    p.add_argument("--language", help="Optional spoken language code, e.g. en or ru")
    p.add_argument("--no-vision", action="store_true", help="Skip Apple Vision labels, OCR and similarity vectors")
    p.add_argument("--describe", choices=("auto", "basic", "clip", "off"), default="auto",
                   help="Describe shots with local CLIP if available, skip CLIP, require it, or skip descriptions")
    p.set_defaults(func=index)
    p = modes.add_parser("search")
    p.add_argument("directory", type=Path)
    p.add_argument("query", nargs="?")
    p.add_argument("--field", choices=("all", "visual", "description", "ocr", "speech"), default="all")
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
