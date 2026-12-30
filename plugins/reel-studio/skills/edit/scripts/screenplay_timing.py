"""Estimate read-aloud time for a hook and the lines that follow it."""
import re
from math import ceil


_WORD = re.compile(r"\d+(?:[.,]\d+)+|[^\W_]+(?:['’‑-][^\W_]+)*")
_STOP = re.compile(r"[.!?…。！？]")
_BREAK = re.compile(r"[,;:–—，、；：]")


def word_count(line):
    """Count spoken tokens, keeping contractions, compounds and decimals together."""
    return sum(1 for _ in _WORD.finditer(line))


def _cost(line, wpm, number):
    # Keep centiseconds multiplied by WPM until the final rounding step.
    # Count one breath per punctuated gap, even with repeated punctuation.
    previous = None
    cost = 0
    for word in _WORD.finditer(line):
        if previous is not None:
            if _STOP.search(line, previous, word.start()):
                cost += 22 * wpm
            elif _BREAK.search(line, previous, word.start()):
                cost += 12 * wpm
        cost += 6000
        previous = word.end()
    if not cost:
        raise ValueError(f"Add spoken words to line {number}.")
    return max(100 * wpm, cost)


def timings(lines, seconds, wpm):
    """Keep the hook at speaking pace and share extra footage across body lines."""
    if type(seconds) is not int or not 10 <= seconds <= 120:
        raise ValueError("Choose a whole number of seconds from 10 to 120.")
    if type(wpm) is not int or not 100 <= wpm <= 200:
        raise ValueError("Choose a whole number from 100 to 200 words per minute.")
    if (not isinstance(lines, (list, tuple)) or len(lines) < 3
            or not all(isinstance(s, str) for s in lines)):
        raise ValueError("Supply a hook and at least two more spoken lines.")

    costs = [_cost(line, wpm, i) for i, line in enumerate(lines, 1)]
    hook, body = costs[0], sum(costs[1:])
    if hook > 400 * wpm:
        raise ValueError(f"Shorten the hook to fit 4s at {wpm} WPM "
                         f"(estimated {hook / (100 * wpm):.2f}s).")
    needed = ceil((hook + body) / (100 * wpm))
    if needed > seconds:
        hint = f" or allow at least {needed}s" if needed <= 120 else ""
        raise ValueError(f"Speech needs about {needed}s at {wpm} WPM. Shorten the script{hint}.")

    # Round cumulative positions so adjacent cuts coincide and the last hits the target.
    available = seconds * 100 * wpm - hook
    edges = [0, round(hook / wpm)]
    elapsed = 0
    for i, cost in enumerate(costs[1:-1], 2):
        elapsed += cost
        ticks = round((hook * body + available * elapsed) / (body * wpm))
        latest = 100 * (seconds - (len(lines) - i))
        edges.append(min(latest, max(edges[-1] + 100, ticks)))
    edges.append(seconds * 100)
    return [(a / 100, b / 100) for a, b in zip(edges, edges[1:])]
