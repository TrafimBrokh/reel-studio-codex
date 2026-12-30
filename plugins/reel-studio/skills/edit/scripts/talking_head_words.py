"""Find literal cutaway cues on the original timed words of a talking head."""
import json
import re
import unicodedata

from caption_emphasis import FILLERS
from project import number, string


# Keep the caption editor's filler vocabulary, including English contractions.
_STOP = FILLERS | frozenset("""
no not don't doesn't didn't isn't wasn't can't won't i've you'll they'd
без все была ее ему меня не нет ни себя тебе чего
""".split())
_TOKEN = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
_PUNCTUATION = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "ё": "е", "\u0301": None})


def _whisper_words(raw):
    # WhisperX can emit both representations. Never duplicate the transcript.
    if "word_segments" in raw:
        segments = [{"words": raw["word_segments"]}]
    else:
        segments = raw.get("segments")
    if not isinstance(segments, list):
        raise ValueError("Expected WhisperX word_segments or segments with words")
    for segment in segments:
        items = segment.get("words") if isinstance(segment, dict) else None
        if not isinstance(items, list) or not items:
            raise ValueError("Each WhisperX segment needs timed words")
        for item in items:
            if not isinstance(item, dict) or "word" not in item:
                raise ValueError("Expected WhisperX entries with word, start and end")
            row = item.copy()
            row["text"] = row.pop("word")
            if "speaker" in segment:
                row.setdefault("speaker", segment["speaker"])
            yield row


def read_timed_words(raw):
    """Validate native or WhisperX word timestamps, retaining word metadata.

    Match karaoke's timing convention: ordered starts in seconds, including
    tokens rounded to zero duration. Never estimate words from segment timing.
    """
    if isinstance(raw, dict):
        raw = list(_whisper_words(raw))
    if not isinstance(raw, list) or not raw:
        raise ValueError("Expected a non-empty array of timed words")
    # Downstream captions may reuse recognizer metadata. Refuse non-JSON
    # numbers now, before the editor reserves any output files.
    json.dumps(raw, allow_nan=False)
    words = []
    for item in raw:
        if not isinstance(item, dict) or not {"start", "end", "text"} <= item.keys():
            raise ValueError("Each word needs start, end and text")
        start = number(item["start"], 0, 86400, "word start")
        number(item["end"], start, 86400, "word end")
        if words and start < words[-1]["start"]:
            raise ValueError("Sort words by start time")
        text = string(item["text"], 256, "word text").strip()
        if len(text.split()) != 1:
            raise ValueError("Supply one word per timestamp, not phrases or subtitles")
        for key in ("breakBefore", "accent"):
            if key in item and type(item[key]) is not bool:
                raise ValueError(f"{key} must be a boolean")
        words.append(dict(item, text=text))
    return words


def _terms(text):
    folded = unicodedata.normalize("NFKC", text).casefold().translate(_PUNCTUATION)
    return tuple(_TOKEN.findall(folded))


def _transcript(words):
    """Retain the source index even for hyphens or multiple tokens in one cue."""
    tokens, indices = [], []
    last_content_end = 0
    speaker = None
    for i, word in enumerate(words):
        text = word["text"]
        turn = speaker is not None and word.get("speaker", speaker) != speaker
        speaker = word.get("speaker", speaker)
        # A sentinel prevents a phrase from jumping over pauses, cuts or turns.
        if tokens and (turn or word.get("breakBefore") or word["start"] - last_content_end > .75):
            tokens.append(None)
            indices.append(None)
        terms = _terms(text)
        if terms:
            tokens.extend(terms)
            indices.extend([i] * len(terms))
            last_content_end = word["end"]
        if text.rstrip().rstrip("\"'”’»)]}").endswith((".", "!", "?", "…")):
            tokens.append(None)
            indices.append(None)
    return tuple(tokens), indices


def match_keywords(words, keywords):
    """Return occurrences in seconds, strongest first at each word onset.

    Pass validated rows from read_timed_words and literal keyword strings.
    Each keyword is one contiguous phrase. Function words inside a phrase must
    match but add no score. Preserve distinct label spellings so callers can
    find all corresponding clips. The zero-based index and text refer to the
    original word rows, even when one row contains several tokens.
    """
    if not isinstance(words, (list, tuple)) or not isinstance(keywords, (list, tuple)):
        raise ValueError("Expected a sequence of timed words and a sequence of keywords")
    by_first = {}
    for keyword in keywords:
        if not isinstance(keyword, str):
            raise ValueError("Keywords must be strings")
        terms = _terms(keyword)
        score = sum(t not in _STOP for t in terms)
        if score:
            by_first.setdefault(terms[0], {})[keyword] = (terms, score)

    tokens, indices = _transcript(words)
    hits = {}
    for pos, token in enumerate(tokens):
        if token not in by_first:
            continue
        for keyword, (terms, score) in by_first[token].items():
            stop = pos + len(terms)
            if tokens[pos:stop] != terms:
                continue
            first, last = indices[pos], indices[stop - 1]
            span = words[first:last + 1]
            hits[first, last, keyword] = dict(
                index=first, start=span[0]["start"], end=max(w["end"] for w in span),
                text=" ".join(w["text"].strip() for w in span), keyword=keyword, score=score)
    return sorted(hits.values(), key=lambda hit: (hit["start"], -hit["score"]))
