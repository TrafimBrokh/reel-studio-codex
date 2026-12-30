"""Resolve HyperFrames layer cues against word timings on the edited timeline."""
import json
from math import ceil
from pathlib import Path

from caption_emphasis import normalize
from project import FRAME_RATES, frames, integer, number, string


_MAX_BYTES = 8 * 1024 * 1024


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate word timing field")
    return data


def _rows(path):
    path = Path(path).expanduser()
    if path.is_symlink() or not path.is_file():
        raise ValueError("--words requires a regular local JSON file")
    with path.open("rb") as source:
        raw = source.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError("--words exceeds 8 MiB")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Check --words UTF-8 JSON and remove duplicate fields") from exc

    # A segment's start cannot tell us when an individual word was spoken.
    if isinstance(data, dict) and "words" not in data:
        segments = data.get("segments")
        if not isinstance(segments, list) or not segments:
            raise ValueError("Expected a words array or segments with timed words")
        for segment in segments:
            if not isinstance(segment, dict) or not isinstance(segment.get("words"), list):
                raise ValueError("Each segment needs individual word timings")
            yield from segment["words"]
    else:
        rows = data["words"] if isinstance(data, dict) else data
        if not isinstance(rows, list) or not rows:
            raise ValueError("Expected an array of timed words")
        yield from rows


def _tokens(text):
    return [token for token in map(normalize, text.split()) if token]


def _window(path, at, duration):
    """Keep words starting in this scene, including recognizer ties."""
    tokens, starts = [], []
    previous = 0
    for i, row in enumerate(_rows(path)):
        if not isinstance(row, dict):
            raise ValueError(f"words[{i}] must have text or word, start and end")
        start = number(row.get("start"), previous, 86400, f"words[{i}].start")
        number(row.get("end"), start, 86400, f"words[{i}].end")
        text = string(row.get("text", row.get("word")), 256, f"words[{i}].text")
        previous = start
        # Use the requested edit window, even if its first frame rounds forward.
        if at <= start < at + duration - 1e-9:
            # Karaoke may have merged several tokens that land on one frame.
            pieces = _tokens(text)
            tokens.extend(pieces)
            starts.extend([start] * len(pieces))
            if len(tokens) > 8192:
                raise ValueError("Too many words in one scene. Check --words uses edited seconds")
    return tokens, starts


def _match(layer, field, tokens, starts):
    phrase = _tokens(string(layer["anchor"], 300, field + ".anchor"))
    if not phrase:
        raise ValueError(f"{field}.anchor needs spoken words")
    hits = [starts[i] for i, token in enumerate(tokens)
            if token == phrase[0] and tokens[i:i+len(phrase)] == phrase]
    if not hits:
        raise ValueError(f"{field}.anchor not found inside the scene. Check --words and --at")
    if len(hits) > 1 and "occurrence" not in layer:
        raise ValueError(f"{field}.anchor is ambiguous. Set occurrence from 1 to {len(hits)}")
    index = integer(layer.get("occurrence", 1), 1, len(hits), field + ".occurrence")
    return hits[index - 1]


def resolve(layers, words, at, duration, fps):
    """Return local cue seconds in stacking order. Layers may reveal together."""
    if type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError(f"Choose fps from {FRAME_RATES}")
    at = number(at, 0, 86400, "at")
    duration = frames(number(duration, 1, 10, "duration"), fps)
    if not isinstance(layers, list) or not 1 <= len(layers) <= 16:
        raise ValueError("Expected 1..16 layers")
    for i, layer in enumerate(layers):
        if not isinstance(layer, dict) or ("cue" in layer) == ("anchor" in layer):
            raise ValueError(f"layers[{i}] needs exactly one of cue or anchor")
        if "occurrence" in layer and "anchor" not in layer:
            raise ValueError(f"layers[{i}].occurrence requires an anchor")

    anchored = any("anchor" in layer for layer in layers)
    if anchored and words is None:
        raise ValueError("Supply --words with edited word timings for narration anchors")
    if not anchored and words is not None:
        raise ValueError("Use --words only with an anchor")
    tokens, starts = _window(words, at, duration) if anchored else ([], [])

    cues = []
    placement = round(frames(at, fps) * fps)
    # At 25 fps the last reveal needs 13 frames to hold for at least 0.5s.
    last_frame = round(duration * fps) - ceil(.5 * fps)
    for i, layer in enumerate(layers):
        field = f"layers[{i}]"
        if "cue" in layer:
            local = number(layer["cue"], 0, duration - .5 + 1e-9, field + ".cue")
            frame = round(frames(local, fps) * fps)
        else:
            onset = _match(layer, field, tokens, starts)
            number(onset - at, 0, duration - .5 + 1e-9, field + ".anchor cue")
            # Snap each absolute time once. Rounding their difference can drift a frame.
            frame = round(frames(onset, fps) * fps) - placement
        cues.append(min(frame, last_frame) / fps)
    return cues
