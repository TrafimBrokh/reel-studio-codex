"""Rank local scene thumbnails and optional shot descriptions against a sentence."""
import argparse
import array
import base64
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

DATA = Path.home()/".local/share/reel-studio"
MODEL = DATA/"models/clip-vit-base-patch32"
REVISION = "6b7c523703ae26e39be4b03774966f8571c7f523"
URL = f"https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/{REVISION}/"
FILES = {
    "tokenizer.json": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
    "onnx/text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "onnx/vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
}


def verified(path, digest):
    if not path.is_file():
        return False
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest() == digest


def models(install=False):
    for filename, digest in FILES.items():
        path = MODEL/Path(filename).name
        if verified(path, digest):
            continue
        if not install:
            raise ValueError(f"{path.name} missing or changed. Run semantic.py setup.")
        MODEL.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=MODEL) as tmp:
            part = Path(tmp)/path.name
            print(f"Downloading {path.name}…", file=sys.stderr)
            subprocess.run(["curl", "-q", "--proto", "=https", "-fsSL", "--retry", "3",
                            "--connect-timeout", "20", "-o", str(part), URL+filename], check=True)
            if not verified(part, digest):
                raise ValueError(f"Incorrect checksum for {filename}")
            part.replace(path)


def runtime():
    deps = ("onnxruntime", "numpy", "tokenizers")
    if all(importlib.util.find_spec(m) for m in deps):
        return
    # The speech environment already includes these three dependencies.
    py = DATA/"speech/bin/python"
    if py.is_file() and Path(sys.prefix) != py.parent.parent:
        os.execv(str(py), [str(py), "-I", "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
    raise ValueError("Install onnxruntime, numpy and tokenizers in your Python environment.")


def session(name):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    return ort.InferenceSession(str(MODEL/f"{name}_model_quantized.onnx"), options,
                                providers=["CPUExecutionProvider"])


def image_encoder():
    import numpy as np
    vision = session("vision")
    mean = np.array([.48145466, .4578275, .40821073], dtype=np.float32)
    std = np.array([.26862954, .26130258, .27577711], dtype=np.float32)

    def encode(path):
        result = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
            "-f", "image2", "-pattern_type", "none", "-i", str(path),
            "-vf", "scale=224:224:force_original_aspect_ratio=increase:flags=bicubic,crop=224:224",
            "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"
        ], stdout=subprocess.PIPE, check=True)
        rgb = np.frombuffer(result.stdout, dtype=np.uint8).reshape((224, 224, 3))
        pixels = (rgb.astype(np.float32)/255 - mean) / std
        return vision.run(["image_embeds"], {"pixel_values": pixels.transpose(2, 0, 1)[None]})[0][0]
    return encode


def text_encoder():
    import numpy as np
    from tokenizers import Tokenizer
    model = session("text")
    tokenizer = Tokenizer.from_file(str(MODEL/"tokenizer.json"))
    tokenizer.enable_truncation(max_length=77)

    def encode(text):
        tokens = tokenizer.encode(text)
        inputs = {"input_ids": tokens.ids, "attention_mask": tokens.attention_mask}
        feed = {i.name: np.array([inputs[i.name]], dtype=np.int64) for i in model.get_inputs()}
        return model.run(["text_embeds"], feed)[0][0]
    return encode


def pack(values):
    data = array.array("f", values)
    if sys.byteorder == "big":
        data.byteswap()
    return base64.b64encode(data).decode("ascii")


def unit(values):
    if isinstance(values, str):
        values = array.array("f", base64.b64decode(values, validate=True))
        if sys.byteorder == "big":
            values.byteswap()
    norm = math.sqrt(sum(float(x)**2 for x in values))
    if len(values) != 512 or not math.isfinite(norm) or norm == 0:
        raise ValueError("Corrupt CLIP vector. Rebuild the semantic index.")
    return [float(x)/norm for x in values]


def thumbnail(folder, scene):
    path = (folder/scene["thumbnail"]).resolve(strict=True)
    if folder not in path.parents or path.suffix.lower() not in (".jpg", ".jpeg") or not path.is_file():
        raise ValueError("Expected a JPEG thumbnail inside the scene index")
    return path


def read(folder):
    data = json.loads((folder/"index.json").read_text(encoding="utf-8"))
    rows = data["scenes"]
    if data["version"] != 1 or not rows or len({s["id"] for s in rows}) != len(rows):
        raise ValueError("Expected a nonempty scenes.py index with unique scene IDs.")
    return data


def build(folder, data, descriptions, encode_image, encode_text):
    if not isinstance(descriptions, dict):
        raise ValueError("Use a JSON object mapping scene IDs to descriptions.")
    unknown = descriptions.keys() - {s["id"] for s in data["scenes"]}
    if unknown:
        raise ValueError(f"Unknown scene IDs: {sorted(unknown)}")
    output = {"revision": REVISION, "vectors": {}}
    for s in data["scenes"]:
        name = s["id"]
        description = descriptions.get(name, s.get("description", ""))
        if not isinstance(description, str):
            raise ValueError(f"Expected description text for {name}")
        description = description.strip()
        old_note = s.get("description")
        if old_note and old_note != description and old_note in s["labels"]:
            s["labels"].remove(old_note)
            s.pop("description", None)
        if description:
            if description not in s["labels"]:
                s["labels"].append(description)
            s["description"] = description
        row = {"image": pack(encode_image(thumbnail(folder, s)))}
        if description:
            row["description"] = pack(encode_text(description))
        output["vectors"][name] = row
    return output


def save(folder, data, embeddings, out):
    out = out.expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError(f"Choose a fresh output directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        target = Path(tmp)/"indexed"
        (target/"thumbs").mkdir(parents=True)
        rows = []
        for i, scene in enumerate(data["scenes"]):
            filename = f"thumbs/{i+1:06}.jpg"
            shutil.copyfile(thumbnail(folder, scene), target/filename)
            rows.append(dict(scene, path=str((folder/scene["path"]).resolve()), thumbnail=filename))
        subset = {r["id"]: embeddings["vectors"][r["id"]] for r in rows}
        exports = {"index.json": dict(data, scenes=rows), "clip.json": dict(embeddings, vectors=subset)}
        vision = folder/"vectors.json"
        if vision.is_file() and not vision.is_symlink():
            vectors = json.loads(vision.read_text(encoding="utf-8"))
            exports["vectors.json"] = {k: vectors[k] for k in subset if k in vectors}
        for filename, obj in exports.items():
            (target/filename).write_text(json.dumps(obj, ensure_ascii=False)+"\n", encoding="utf-8")
        target.rename(out)


def rank(data, embeddings, query, encode_text):
    if embeddings["revision"] != REVISION or not query.strip():
        raise ValueError("Use the current index format and a non-empty query.")
    q = unit(encode_text(query))
    terms = set(re.findall(r"\w+", query.casefold()))
    hits = []
    for s in data["scenes"]:
        vecs = embeddings["vectors"][s["id"]]
        cos = {key: sum(a*b for a, b in zip(q, unit(value))) for key, value in vecs.items()}
        text = " ".join([*s["labels"], s["speech"], s["ocr"]]).casefold()
        coverage = len(terms.intersection(re.findall(r"\w+", text))) / max(1, len(terms))
        # Image and text encoders have different cosine baselines. Only boost close notes.
        score = cos["image"] + .80*max(0, cos.get("description", 0)-.88) + .08*coverage
        hits.append(dict(s, score=round(score, 6), evidence=dict(cos, wordOverlap=coverage)))
    return sorted(hits, key=lambda hit: -hit["score"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("setup", help="Download and verify the two CLIP encoders and tokenizer")
    idx = modes.add_parser("index", help="Embed an existing scenes.py index")
    idx.add_argument("directory", type=Path)
    idx.add_argument("--descriptions", type=Path, help="JSON object mapping scene IDs to shot descriptions")
    idx.add_argument("--out", type=Path, required=True)
    search = modes.add_parser("search")
    search.add_argument("directory", type=Path)
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--out", type=Path, help="Write the ranked selection as a new browser index")
    search.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        runtime()
        models(args.action == "setup")
        if args.action == "setup":
            print(f"Verified CLIP at {MODEL}")
            return
        folder = args.directory.expanduser().resolve(strict=True)
        data = read(folder)
        if args.action == "index":
            notes = json.loads(args.descriptions.read_text(encoding="utf-8")) if args.descriptions else {}
            include_text = notes or any(s.get("description") for s in data["scenes"])
            embeddings = build(folder, data, notes, image_encoder(), text_encoder() if include_text else None)
            save(folder, data, embeddings, args.out)
            print(f"Indexed {len(data['scenes'])} shots in {args.out}")
            return
        if args.limit < 1:
            raise ValueError("Use a positive --limit.")
        embeddings = json.loads((folder/"clip.json").read_text(encoding="utf-8"))
        hits = rank(data, embeddings, args.query, text_encoder())[:args.limit]
        if args.out:
            save(folder, dict(data, scenes=hits), embeddings, args.out)
        if args.json:
            print(json.dumps(hits, ensure_ascii=False, indent=2))
        else:
            for hit in hits:
                print(f"{hit['id']}  {hit['score']:.3f}  {hit['path']}  "
                      f"[{hit['start']:.3f}–{hit['end']:.3f}s]  {hit.get('description', '')}")
    except (OSError, KeyError, TypeError, ValueError, ImportError, subprocess.SubprocessError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
