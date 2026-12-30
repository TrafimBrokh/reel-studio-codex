"""Derive reviewable copy from complete spoken lines, with no external lookups."""
import re
import unicodedata


def contains_phrase(text, phrase):
    """Match whole tokens in order. A word inside another word is not a match."""
    def tokens(value):
        return re.findall(r"\w+", unicodedata.normalize("NFC", value).casefold())

    needle, words = tokens(phrase), tokens(text)
    return bool(needle) and any(words[i:i + len(needle)] == needle for i in range(len(words) - len(needle) + 1))


def line_key(line):
    return " ".join(unicodedata.normalize("NFC", line).casefold().split())


# Screenplay and plan files identify their closing line. For plain text, only
# separate recognisable social requests from the rest of the spoken material.
SOCIAL = re.compile(
    r"^(?:save this|follow (?:me|us|for)|subscribe|share this|leave a comment|comment|"
    r"сохрани(?:те)?|подпиши(?:сь|тесь)|поделись|поделитесь|напиши(?:те)? в комментариях)\b", re.I)


def prompts(language, keyword):
    if language == "ru":
        if keyword:
            return (f"Хотите продолжение? Напишите «{keyword}» в комментариях.",
                    f"Кто за вторую часть? Пишите «{keyword}».",
                    f"Если хотите подробный разбор, оставьте комментарий «{keyword}».")
        return ("Сохраните, чтобы вернуться к этому позже.",
                "Что вы заметили первым?", "Что стоит разобрать подробнее?")
    if keyword:
        return (f"Want to see more? Comment “{keyword}”.",
                f"Who wants a part two? Drop “{keyword}” below.",
                f"Leave a comment with “{keyword}” if you’d like a longer walkthrough.")
    return ("Save this for later.", "What caught your eye first?", "Which part should we unpack next?")


def copy_lines(script):
    """Keep the original request out of the tag pool and any replacement CTA."""
    lines = script.lines
    if len(lines) > 1 and (lines[-1] == script.cta or SOCIAL.match(lines[-1])):
        return lines[:-1], lines[-1]
    return lines, None


def descriptions(body, close, language, keyword, frequency):
    """Select a distinctive detail when several edits share the opening."""
    instagram, tiktok, youtube = prompts(language, keyword)
    if close and not keyword:
        instagram = tiktok = youtube = close

    # Keep whole lines in order, preserving the hook and last detail. Limit
    # longer edits to six lines and include a detail uncommon in this batch.
    focus = None
    if len(body) > 1:
        focus = min(range(1, len(body)), key=lambda i: frequency[line_key(body[i])])
    if len(body) > 6:
        indices = {0, focus, len(body) - 1}
        for i in range(1, 6):
            if len(indices) == 6:
                break
            indices.add(i)
        story = [body[i] for i in sorted(indices)]
    else:
        story = body
    short = [body[0]]
    if focus is not None and (not close or keyword or len(body) > 2):
        short.append(body[focus])
    # The opening is also the default Shorts title. Use the supporting lines
    # for its description, except when the source has only one factual line.
    return {
        "instagram": "\n\n".join(story + [instagram]),
        "tiktok": " ".join(short + [tiktok]),
        "youtube": "\n".join((story[1:] or story) + [youtube]),
    }
