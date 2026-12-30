"""Recognise explicit English and Russian listening descriptors in mood labels."""
import re
import unicodedata


_LABELS = {
    "calm": "relaxed relaxing mellow gentle peaceful tranquil спокойствие",
    "energetic": "upbeat lively dynamic punchy бодрость энергичность драйв",
    "bright": "brightly brightness яркость",
    "dark": "darkness мрак",
    "steady": "consistent constant ровность стабильность",
    "building": "rising crescendo buildup swelling нарастание нарастает усиливается крещендо",
    "fading": "diminishing decrescendo diminuendo fadeout затухание затихание спад затихает затухает",
}

# Restrict stems to adjective endings to avoid partial matches such as «ровнять».
_STEMS = {
    "calm": "спокойн расслабленн умиротворенн мягк",
    "energetic": "энергичн бодр динамичн драйвов",
    "bright": "ярк светл звонк",
    "dark": "темн мрачн",
    "steady": "ровн стабильн размеренн равномерн",
    "building": "нарастающ",
    "fading": "затухающ затихающ угасающ",
}
_ENDINGS = ("ый ий ая ое ее ые ие ого его ой ей ых их ому ему ым им ую ыми ими ом ем о е").split()
_TERMS = {word: mood for mood, words in _LABELS.items() for word in [mood, *words.split()]}
_TERMS.update({stem + ending: mood for mood, stems in _STEMS.items()
               for stem in stems.split() for ending in _ENDINGS})
_PAIRS = {("high", "energy"): "energetic", ("low", "energy"): "calm",
          ("even", "pace"): "steady", ("even", "tempo"): "steady",
          ("build", "up"): "building", ("fade", "out"): "fading"}



def query_terms(text):
    """Keep explicit pairs together before deduplicating any search terms."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    words = re.findall(r"[^\W_]+", text)
    if words == ["even"]:
        return {"even": "steady"}
    terms = {}
    i = 0
    while i < len(words):
        pair = tuple(words[i:i+2])
        if pair in _PAIRS:
            terms[" ".join(pair)] = _PAIRS[pair]
            i += 2
        else:
            terms[words[i]] = _TERMS.get(words[i])
            i += 1
    return terms
