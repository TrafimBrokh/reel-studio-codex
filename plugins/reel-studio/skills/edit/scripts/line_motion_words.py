"""Locate spoken lines and recover their exact transcript text and reveal frames."""
from collections import deque
from dataclasses import dataclass
from math import ceil
import unicodedata

import hf_timing
from project import FRAME_RATES, frames, number, string


@dataclass
class _Word:
    index: int
    text: str
    start: float
    end: float
    tokens: list
    before: str = ""
    after: str = ""


def _tokens(text):
    result = []
    for token in text.split():
        if any(c.isdigit() for c in token):
            # Keep leading decimals and signs. A request for 5 must never select .5.
            token = unicodedata.normalize("NFKC", token).casefold()
            result.append(token.lstrip("«“‘([{\"'").rstrip(".,!?…:;،؛؟»”’)]}\"'"))
        else:
            # Preserve standalone punctuation, particularly split signs before numbers.
            result.extend(hf_timing._tokens(token.strip("،؛؟")) or [token])
    return result


def _text(value, limit, field):
    text = string(value, limit, field).strip()
    if not text.isprintable():
        raise ValueError(f"Use one printable line for {field}")
    return text


def _words(path):
    previous = 0
    last = None
    for i, row in enumerate(hf_timing._rows(path)):
        if not isinstance(row, dict):
            raise ValueError(f"Expected a timed word at words[{i}]")
        start = number(row.get("start"), previous, 86400, f"words[{i}].start")
        end = number(row.get("end"), start, 86400, f"words[{i}].end")
        previous = start
        text = _text(row.get("text", row.get("word")), 256, f"words[{i}].text")
        tokens = _tokens(text)
        # Keep adjacent raw tokens for the quantity check, even punctuation-only
        # rows that are skipped during spoken-phrase matching.
        if last is not None:
            last.after = text.split()[0]
        last = _Word(i, text, start, end, tokens, last.text.split()[-1] if last else "")
        if tokens:
            yield last


def _find(rows, phrase, occurrence, field):
    """Match whole timing rows, including overlapping repetitions of the phrase."""
    target = _tokens(phrase)
    if not target:
        raise ValueError(f"{field} needs spoken words")
    window = deque()
    length = count = 0
    selected = None
    for row in rows:
        window.append(row)
        length += len(row.tokens)
        while length > len(target):
            length -= len(window.popleft().tokens)
        if length != len(target) or window[0].tokens[0] != target[0]:
            continue
        if [part for word in window for part in word.tokens] == target:
            count += 1
            if count == (occurrence or 1):
                selected = list(window)
    if not count:
        raise ValueError(f"{field} not found. Match consecutive complete timed words")
    if count > 1 and occurrence is None:
        hint = "set --occurrence" if field == "line" else "choose a unique phrase in the line"
        raise ValueError(f"Ambiguous {field} ({count} matches), {hint}")
    if selected is None:
        raise ValueError(f"Choose --occurrence from 1 to {count}")
    return selected


def select(words, line, occurrence, beats, fps, *, numeric=False, end_limit=None):
    """Resolve a line and its ordered beats on the edited recording's frame clock."""
    if type(fps) is not int or fps not in FRAME_RATES:
        raise ValueError(f"Choose fps from {FRAME_RATES}")
    if occurrence is not None and (type(occurrence) is not int or occurrence < 1):
        raise ValueError("Use a positive whole number for --occurrence")
    if not isinstance(beats, list) or len(beats) > 4:
        raise ValueError("Supply up to four beats")
    rows = _find(_words(words), _text(line, 300, "line"), occurrence, "line")
    original = _text(" ".join(row.text for row in rows), 300, "matched line")
    placement = round(frames(rows[0].start, fps) * fps)
    spoken_end = max(row.end for row in rows)
    stop = max(spoken_end, rows[-1].start + .55)
    length = max(fps, ceil(stop * fps - 1e-9) - placement)
    if end_limit is not None:
        # Only the extra hold may be shortened at the end of the edit. Keep
        # the whole spoken line and the compositor's half-second final reveal.
        available = round(end_limit * fps) - placement
        final_cue = round(frames(rows[-1].start, fps) * fps) - placement
        if spoken_end > end_limit + 1e-8 or available < max(fps, final_cue + ceil(.5 * fps)):
            raise ValueError("Choose a line that fits inside the existing edit with a final half-second hold")
        length = min(length, available)
    if length > 10 * fps:
        raise ValueError("Choose a shorter line. The animation needs to fit within 10 seconds")

    def cue(row):
        return (round(frames(row.start, fps) * fps) - placement) / fps

    selected = []
    previous = -1
    for i, beat in enumerate(beats):
        field = f"beat {i + 1}"
        part = _find(rows, _text(beat, 36, field), None, field)
        if part[0].index <= previous:
            raise ValueError("Use non-overlapping beats in spoken order")
        previous = part[-1].index
        onset = cue(part[0])
        if selected and onset <= selected[-1]["cue"]:
            raise ValueError("Choose beats that start on distinct frames")
        text = _text(" ".join(row.text for row in part), 36, "matched beat")
        if numeric:
            from line_motion_facts import check_context
            check_context(text, part[0].before, part[-1].after)
        selected.append(dict(text=text, cue=onset))

    return dict(line=original, at=placement / fps, duration=length / fps,
                words=[dict(text=row.text, cue=cue(row)) for row in rows], beats=selected)
