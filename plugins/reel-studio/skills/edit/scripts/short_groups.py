"""Phrase boundaries for short captions with independently timed words."""
import math


_CLOSERS = "\"'”’»)]}」』"
_TITLES = {"mr.", "mrs.", "ms.", "dr.", "prof.", "г-н.", "г-жа."}
_LINKS = frozenset("""
a an the and or but to of in on for with from at by into my your our their
и а но или в во на для по с со к ко из у от до без под за не
""".split())


def _sentence_end(text):
    tail = text.rstrip(_CLOSERS)
    return tail.endswith((".", "!", "?", "…", "。", "！", "？")) and tail.casefold() not in _TITLES


def _cut_cost(left, right):
    """Prefer a clause or breath boundary over splitting a short linked phrase."""
    tail = left["text"].rstrip(_CLOSERS)
    if tail.endswith((",", ";", ":", "—", "–", "，", "、", "；", "：")):
        return -2
    if right["start"] - left["end"] >= .2 - 1e-9:
        return -1
    if tail.casefold() in _LINKS:
        return 4
    return 2


def _split_run(run):
    if len(run) <= 3:
        yield run
        return

    # Solve each suffix once. Never leave a lone word, and prefer triples on ties.
    n = len(run)
    cost = [0] * (n + 1)
    size = [0] * n
    for i in range(n - 2, -1, -1):
        for width in (3, 2):
            end = i + width
            if end > n or end == n - 1:
                continue
            score = 0 if end == n else _cut_cost(run[end - 1], run[end]) + cost[end]
            if not size[i] or score < cost[i]:
                cost[i], size[i] = score, width
    i = 0
    while i < n:
        yield run[i:i + size[i]]
        i += size[i]


def group_words(words, *, gap=0.55):
    """Group normalised, chronological words in seconds without changing their timing.

    Only an isolated word between speech boundaries gets a caption of its own.
    Each input dict occurs in the output in order so every word can be highlighted.
    """
    if isinstance(gap, bool) or not isinstance(gap, (int, float)) or not math.isfinite(gap) or gap <= 0:
        raise ValueError("gap must be a positive number of seconds")
    groups, run = [], []
    for word in words:
        if run and (word.get("breakBefore") or word.get("speaker") != run[-1].get("speaker")
                    or word["start"] - run[-1]["end"] >= gap - 1e-9
                    or _sentence_end(run[-1]["text"])):
            groups.extend(_split_run(run))
            run = []
        run.append(word)
    if run:
        groups.extend(_split_run(run))
    return groups
