"""Measure speech in the opening window using words on the edited timeline."""

from project import number, string


MIN_PAUSE = .45


def _spoken(words, seconds):
    """Clip each spoken word to the window, ignoring punctuation-only rows."""
    for row in words:
        if not isinstance(row, dict):
            raise ValueError("Expected a timed word")
        start = number(row.get("start"), -86400, 86400, "word start")
        end = number(row.get("end"), start, 86400, "word end")
        start, end = max(0., float(start)), min(seconds, float(end))
        if start >= end:
            continue
        text = string(row.get("text"), 256, "word text")
        if not any(char.isalnum() for char in text):
            continue
        for flag in ("accent", "breakBefore"):
            if flag in row and type(row[flag]) is not bool:
                raise ValueError(f"{flag} must be a boolean")
        yield start, end, row


def analyze(words, seconds=5):
    """Measure words per full window second and gaps of at least 450 ms.

    Pauses include leading and trailing gaps in the supplied speech timings,
    even when other audio is playing. Accent candidates mark speech onsets,
    explicit emphasis or breaks, and changes between known speakers.
    """
    seconds = float(number(seconds, 1e-6, 86400, "opening seconds"))
    if not isinstance(words, (list, tuple)):
        raise ValueError("Expected a list of mapped words")
    spoken = sorted(_spoken(words, seconds), key=lambda item: item[0])
    pauses, accents = [], []
    covered = 0.
    speaker = None

    def pause_until(at):
        # Permit exact threshold gaps after floating-point timestamp remapping.
        if at - covered >= MIN_PAUSE - 1e-9:
            pauses.append(dict(start=covered, end=at))
            return True
        return False

    for i, (start, end, row) in enumerate(spoken):
        after_pause = pause_until(start)
        current = row.get("speaker")
        turn = speaker is not None and current is not None and speaker != current
        if current is not None:
            speaker = current
        if i == 0 or after_pause or turn or row.get("accent") or row.get("breakBefore"):
            if not accents or accents[-1] != start:
                accents.append(start)
        # A shorter overlapping word must not create silence inside a longer one.
        covered = max(covered, end)
    pause_until(seconds)
    longest = max((p["end"] - p["start"] for p in pauses), default=0.)
    return dict(words=len(spoken), pace=len(spoken) / seconds, longestPause=round(longest, 9),
                pauses=pauses, accents=accents)
