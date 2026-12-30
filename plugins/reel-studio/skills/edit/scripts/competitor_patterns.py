"""Conservative first-line cues and original filming tests for a ranked pair."""
import re

from plan_niche import FOCUS


# Label only the opening words. These are language cues, not visual analysis.
CUES = {
    "warning": r"stop|don['’]t|never|avoid|стоп|никогда|не (?:делай\w*|надо|стоит|повторяй\w*)",
    "number": r"\d+|one|two|three|four|five|ten|один|одна|два|две|три|четыре|пять|десять",
    "how-to": r"how to|here['’]s how|let me show|вот как|покажу|как (?:сделать|начать|настроить)",
    "question": r"why|when|who|what|which|where|how|did you|can you|почему|зачем|кто|что|где|как|когда|знаете ли",
    "comparison": r"before and after|instead of|до и после|вместо|сравним",
}

# A proposed first line and a way to film the answer from scratch.
TESTS = {
    "question": ("Can you tell which take came first?",
                 "Hide the labels, replay {detail}, then reveal both settings for {variable}."),
    "warning": ("Don't commit to the first take yet.",
                "Film a second try with a different value for {variable}. Check {detail} side by side."),
    "number": ("Two takes, one change.",
               "Number both takes, vary {variable} and let viewers vote before you zoom in on {detail}."),
    "how-to": ("Here's how I check my setup.",
               "Show how you adjust {variable} in real time. Freeze on {detail} at the checkpoint."),
    "comparison": ("Before and after, from the same angle.",
                   "Match the frames, change {variable} and overlay the two views of {detail}."),
    "unclassified": ("Watch the edge of the frame.",
                     "Open tight on {detail}, then pull back to show how you set up {variable}."),
    "unknown": ("What happens if I change just one thing?",
                "Record your own baseline, change {variable} and replay {detail} from both attempts."),
    "reverse": ("This was the last frame. Can you retrace my steps?",
                "Start on {detail}, then play the setup backwards until viewers can spot {variable}."),
}

REASONS = {
    "question": "An unanswered question may keep viewers watching until the answer appears.",
    "number": "A count may set an expectation that viewers wait to see fulfilled.",
    "warning": "Viewers may stay to learn whether they make the same mistake.",
    "how-to": "A promised demonstration may make the next step worth waiting for.",
    "comparison": "A contrast may prompt viewers to check whether they can spot the difference.",
}


def _hook(post):
    opening = post.get("opening") or {}
    text = opening.get("text")
    if opening.get("source") not in ("transcript", "whisper") or not isinstance(text, str) or not text.strip():
        return "unknown"
    first = " ".join(text[:240].casefold().split())
    first = re.sub(r"^\W+", "", first)
    first = re.split(r"[.!…]", first, 1)[0]
    if "?" in first:
        return "question"
    for cue, pattern in CUES.items():
        if re.match(r"(?:" + pattern + r")\b", first):
            return cue
    if re.search(r"\b(?:versus|vs|против)\b", first):
        return "comparison"
    return "unclassified"


def _format(post):
    kind = post.get("type")
    return kind if kind in ("reel", "carousel", "image", "video", "photo", "short") else "unknown"


def _summary(post, hook):
    multiple = post.get("breakout")
    result = f"format {_format(post)}, hook {hook}"
    if isinstance(multiple, (int, float)):
        result += f", {multiple:.4g}× median"
    return result


def analyze(standout, typical, niche):
    """Use only the supplied speech and metadata. No caption fallback or causal claims."""
    hook = _hook(standout)
    other = _hook(typical or {})
    contrast = "Standout " + _summary(standout, hook)
    contrast += " vs typical " + _summary(typical, other) if typical else ". No typical post."
    if hook == "unknown":
        reason = "No timed standout opening. Test an immediate result shot against a setup shot."
    elif hook == "unclassified":
        reason = "No recognised opening cue. Test a close-up against a wide first shot."
    elif hook == other:
        reason = f"Both share the {hook} cue. Try revealing the result one second in vs four seconds in."
    else:
        reason = REASONS[hook]
        if other == "unknown":
            reason += " The typical opening is unavailable for comparison."
    if standout.get("low_confidence"):
        reason += " Small sample."
    if typical and _format(standout) != _format(typical):
        reason += " Check the difference in reported formats."
    reason += " Test one change on the same footage and compare three-second retention."

    topic = " ".join((niche or "your niche").split())
    variable, detail = "the camera angle", "the first visible change"
    if re.search(r"\b(?:desk|workspace|рабоч(?:ий стол|ее место))\b", topic.casefold()):
        variable, detail = "monitor angle", "the reflection on the screen"
    elif re.search(r"\b(?:travel\w*|trip|tour\w*|путешеств\w*|маршрут\w*)\b", topic.casefold()):
        variable, detail = "the route to the viewpoint", "the first glimpse of the skyline"
    for pattern, (_, setting, feature), _ in FOCUS:
        if re.search(r"\b(?:" + pattern + r")\b", topic.casefold()):
            variable, detail = setting, feature
            break
    # Rotate independent briefs when the export contains metrics alone.
    test = hook
    if hook == "unknown":
        test = ("unknown", "reverse")[(standout.get("row", 1) - 1) % 2]
    line, shoot = TESTS[test]
    idea = f'{topic} — “{line}” ' + shoot.format(variable=variable, detail=detail)
    return dict(hook=hook, typical_hook=other, format=_format(standout), contrast=contrast,
                hypothesis=reason, idea=idea)
