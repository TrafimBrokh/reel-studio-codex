"""Offline phrase-level keyword selection and frame-aligned accent animation."""
from collections import Counter
import unicodedata


FILLERS = frozenset("""
a an the and or so then if for of as at on in by to up from out with but into how when who where
what which why that this these those here there i me my we our you your he him his she her it its
they them their is am are was were be been being have has had do does did can could would should
will just really very like also well now um uh yeah okay i'm it's we're you're that's
и или а но как это этот эта то что так вот ведь да же на по для из в во за с со от о об до у
над под при к ко если когда где ли бы ну чтобы который потом уже мы вы я ты он она оно они их
мне нас вас его моё мой твой ваш наш есть было был были быть будет тут здесь там очень
тоже ещё еще просто только сейчас вообще значит короче типа
""".split())


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("’", "'").strip(
        " \t\n.,!?…:;«»“”‘\"'()[]{}—–")


def vocabulary(words):
    return Counter(normalize(token) for w in words for token in w["text"].split())


def accents(group, settings, counts, fps):
    """Match requested terms first. Auto mode chooses at most one other content word."""
    terms = {normalize(t) for t in settings["keywords"]}
    chosen = {}
    candidates = []
    for i, word in enumerate(group):
        # The recogniser can place several tokens on a single video frame.
        for token in word["text"].split():
            key = normalize(token)
            if key in terms:
                chosen[i] = "keyword"
                continue
            if not settings["emphasis"] or not key or key in FILLERS:
                continue
            numeric = any(c.isdigit() for c in key)
            if not any(c.isalnum() for c in key):
                continue
            if len(key) < 3 and not (numeric or token.isupper()):
                continue
            # Repeated topics, figures, names and longer spoken beats are useful cues.
            score = min(len(key), 10)*.18 + min(3, counts[key]-1)*.55
            score += min(.6, (word["end"]-word["start"])/fps)*1.5
            score += 4*numeric + 2*token.isupper() + (i > 0 and token.istitle())
            score += .5*token.endswith(("!", "?"))
            candidates.append((score, i))
    if not chosen and candidates:
        chosen[max(candidates)[1]] = "auto"
    return chosen


def poses(start, end, fps, animate):
    """Short attack, peak, settle, hold. Bound the number of extra image clips."""
    if not animate or end-start < 2:
        yield start, end, 1
        return
    peak = min(end-start-1, max(1, round(.04*fps)))
    settle = min(end-start, max(peak+1, round(.10*fps)))
    yield start, start+peak, .9
    yield start+peak, start+settle, 1.1
    if start+settle < end:
        yield start+settle, end, 1
