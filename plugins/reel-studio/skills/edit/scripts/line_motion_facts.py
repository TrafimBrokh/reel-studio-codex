"""Read chart values from two literal timed phrases without converting their units."""
import re


# Three digits after a separator can denote grouping, so allow at most two.
# Accept one sentence terminator from the transcript, never a leading sign or dot.
_QUANTITY = re.compile(r"([0-9]{1,12}(?:[.,][0-9]{1,2})?) *([A-Za-zА-Яа-яЁё%×]*)[.,:;!?]?")

# Only alternate spellings of the same unit share a scale.
_SPELLINGS = (
    "ms millisecond milliseconds мс миллисекунда миллисекунды миллисекунд",
    "s sec secs second seconds с сек секунда секунды секунд",
    "min mins minute minutes мин минута минуты минут",
    "h hr hrs hour hours ч час часа часов",
    "km kilometer kilometers kilometre kilometres км километр километра километров",
    "kg kilogram kilograms кг килограмм килограмма килограммов",
    "g gram grams г грамм грамма граммов",
    "px pixel pixels пиксель пикселя пикселей",
    "x ×",
    "fps",
    "%",
)
_UNITS = {word: names[0] for names in map(str.split, _SPELLINGS) for word in names}
_UNITS[""] = ""
# Preserve case for storage sizes where a lower-case b denotes bits.
_BYTES = {"MB": "MB", "МБ": "MB", "GB": "GB", "ГБ": "GB", "TB": "TB", "ТБ": "TB"}


def check_context(text, before, after):
    """Reject split signs, digit groups and omitted measurement units."""
    if (before.casefold() in (".", ",", "-", "–", "—", "+", "−", "/", "minus", "минус")
            or re.fullmatch(r"[0-9]+[.,]?", before)):
        raise ValueError("Keep the complete signed or decimal expression together. Check the transcript.")
    match = _QUANTITY.fullmatch(text)
    if match and not match[2]:
        unit = after.strip(".,:;!?").casefold()
        if (unit in _UNITS and unit or unit in ("mb", "gb", "tb", "мб", "гб", "тб", "percent", "процентов")
                or re.match(r"[0-9]", after)):
            raise ValueError("Select the complete quantity including its unit in each --beat")


def _measure(beat):
    text = beat.get("text") if isinstance(beat, dict) else None
    if not isinstance(text, str) or not 1 <= len(text) <= 36 or not text.isprintable():
        raise ValueError("Each quantity needs one short timed phrase")
    match = _QUANTITY.fullmatch(text.strip())
    if not match:
        raise ValueError("Use an unsigned numeral with up to 12 digits and two decimal places, "
                         "optionally followed by one unit")
    unit = _BYTES.get(match[2], _UNITS.get(match[2].casefold()))
    if unit is None:
        raise ValueError("Choose a supported unit such as seconds, min, kg, GB or %")
    return float(match[1].replace(",", ".")), unit


def quantities(beats, mode):
    """Return the raw values in spoken order. Keep the literal text for labels."""
    if mode not in ("compare", "progress") or not isinstance(beats, list) or len(beats) != 2:
        raise ValueError("Compare and progress each require exactly two numeric beats")
    (first, left), (second, right) = map(_measure, beats)
    if left != right:
        raise ValueError("Use the same unit for both beats or two bare numbers")
    if mode == "progress":
        if left != "%" or max(first, second) > 100:
            raise ValueError("Progress needs two explicit percentages from 0% to 100%")
    elif max(first, second) == 0:
        raise ValueError("Compare needs at least one positive value for its scale")
    return [first, second]
