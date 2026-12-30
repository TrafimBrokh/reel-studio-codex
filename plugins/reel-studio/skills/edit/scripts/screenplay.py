"""Check an original Codex or creator brief and prepare a private, timed shoot sheet."""
import argparse
import json
import os
from pathlib import Path
import re

from captions import timecode
from content_plan import local_text, md
from hook_library import load_cards
from screenplay_timing import timings, word_count


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Remove duplicate JSON keys.")
    return result


def line(value, label, limit=320):
    if not isinstance(value, str) or not value.isprintable() or not 1 <= len(value.strip()) <= limit:
        raise ValueError(f"{label} needs one printable line of 1–{limit} characters.")
    return " ".join(value.split())


def items(data, key, low, high):
    values = data.get(key)
    if not isinstance(values, list) or not low <= len(values) <= high:
        count = f"exactly {low}" if low == high else f"{low}–{high}"
        raise ValueError(f"Supply {count} entries for {key}.")
    return values


def index(value, label, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f"{label} must be a whole number from 1 to {maximum}.")
    return value


def check_arc(hooks, beats, required):
    cards = load_cards() if any("archetype" in h for h in hooks) else {}
    seen = set()
    for i, hook in enumerate(hooks, 1):
        if required or "archetype" in hook or "proof_beat" in hook:
            tag = hook.get("archetype")
            if tag not in cards:
                raise ValueError(f"Hook {i} needs a known archetype from hook_library.py.")
            if tag in seen:
                raise ValueError(f"Hook {i} repeats an archetype. Choose a different approach.")
            seen.add(tag)
            # Beat numbers omit the opening. The last beat is the close, after the evidence.
            number = index(hook.get("proof_beat"), f"Hook {i} proof_beat", len(beats) - 1)
            hook["proof_fact"] = beats[number - 1]["fact"]
        if required:
            feelings = {re.sub(r"[\W_]+", "", s.get("emotion", "").casefold()) for s in [hook] + beats}
            if "" in feelings or len(feelings) < 2:
                raise ValueError(f"Hook {i} needs an emotion on every shot and at least one change.")


def prepare(data, pick=None, require_arc=False):
    if not isinstance(data, dict) or data.get("language") not in ("en", "ru"):
        raise ValueError("Expected a JSON object with language en or ru.")
    script = {key: line(data.get(key), key) for key in
              ("title", "language", "brand", "audience", "goal", "bucket", "keyword")}
    script.update(seconds=data.get("seconds"), wpm=data.get("wpm", 150),
                  pick=index(data.get("pick", 1) if pick is None else pick, "pick", 5))
    for key in ("facts", "setup"):
        script[key] = [line(v, key, 500) for v in items(data, key, 1, 24)]

    def scene(raw, label, hook=False, closing=False):
        if not isinstance(raw, dict):
            raise ValueError(f"{label} must be an object.")
        result = {key: line(raw.get(key), f"{label}.{key}", limit)
                  for key, limit in (("spoken", 320), ("visual", 500), ("super", 65))}
        if "[[" in result["spoken"]:
            raise ValueError(f"Use plain speech without voice commands in {label}.")
        if hook:
            result["angle"] = line(raw.get("angle"), label + ".angle", 80)
            if "archetype" in raw:
                result["archetype"] = line(raw["archetype"], label + ".archetype", 80)
            if "proof_beat" in raw:
                result["proof_beat"] = raw["proof_beat"]
            if "reason" in raw:
                result["reason"] = line(raw["reason"], label + ".reason")
        if "emotion" in raw:
            result["emotion"] = line(raw["emotion"], label + ".emotion", 100)
        if "fact" in raw or not (hook or closing):
            result["fact"] = index(raw.get("fact"), label + ".fact", len(script["facts"]))
        if "asset" in raw:
            result["asset"] = line(raw["asset"], label + ".asset")
        return result

    hooks = [scene(h, f"hooks[{i}]", hook=True) for i, h in enumerate(items(data, "hooks", 5, 5))]
    for key in ("angle", "spoken", "visual"):
        keys = {re.sub(r"[\W_]+", "", h[key].casefold()) for h in hooks}
        if "" in keys or len(keys) != 5:
            raise ValueError(f"Give each hook a distinct {key}.")
    body = items(data, "beats", 2, 36)
    beats = [scene(v, f"beats[{i}]", closing=i == len(body)-1) for i, v in enumerate(body)]
    check_arc(hooks, beats, require_arc)
    # Check every alternate against the same body so a hook swap stays shootable.
    for i, hook in enumerate(hooks, 1):
        lines = [part["spoken"] for part in [hook] + beats]
        try:
            spans = timings(lines, script["seconds"], script["wpm"])
        except ValueError as exc:
            raise ValueError(f"Hook {i}. {exc}") from exc
        hook["seconds"] = spans[0][1]
        if i == script["pick"]:
            script["words"] = sum(map(word_count, lines))
            script["shots"] = [dict(part, start=start, end=end)
                               for part, (start, end) in zip([hook] + beats, spans)]
    script["hooks"] = hooks
    script["cta"] = beats[-1]["spoken"]
    return script


def sheet(script):
    def tr(en, ru):
        return ru if script["language"] == "ru" else en

    out = ["# " + md(script["title"]), "",
           f"{script['seconds']} {tr('sec', 'сек')} · {tr('Words', 'Слов')} {script['words']} · "
           f"{tr('Pace in WPM', 'Темп, сл/мин')} {script['wpm']}", ""]
    for key, label in (("brand", tr("Voice", "Стиль")), ("bucket", tr("Series", "Рубрика")),
                       ("audience", tr("Viewer", "Зритель")), ("goal", tr("Goal", "Цель")),
                       ("keyword", tr("Keyword", "Ключевая фраза")), ("cta", tr("Close", "Финал"))):
        out.append(f"- **{label}** · {md(script[key])}")
    out += ["", "## " + tr("Filming setup", "Подготовка к съёмке"), ""]
    out.extend("- [ ] " + md(item) for item in script["setup"])
    out += ["", "## " + tr("Five openings", "Пять вариантов начала"), ""]
    for n, hook in enumerate(script["hooks"], 1):
        mark = "✓ " if n == script["pick"] else ""
        out += [f"**{mark}{n}. {md(hook['angle'])}** · {hook['seconds']:.2f} {tr('sec', 'сек')}", "",
                f"- {tr('Say', 'Речь')} · {md(hook['spoken'])}",
                f"- {tr('Show', 'Кадр')} · {md(hook['visual'])}",
                f"- {tr('On screen', 'Текст')} · {md(hook['super'])}"]
        if "archetype" in hook:
            out.append(f"- {tr('Opening', 'Приём')} · {md(hook['archetype'])} · "
                       f"{tr('Proof in shot', 'Подтверждение в кадре')} {hook['proof_beat'] + 1} · "
                       f"{tr('Fact', 'Факт')} {hook['proof_fact']}")
        if "emotion" in hook:
            out.append(f"- {tr('Intended feeling', 'Задуманная эмоция')} · {md(hook['emotion'])}")
        if "reason" in hook:
            out.append(f"- {tr('Why this works here', 'Почему подходит')} · {md(hook['reason'])}")
        out.append("")
    out += ["## " + tr("Timed script and shot list", "Сценарий и план съёмки"), "",
            tr("Estimated cues. Time a rehearsal before recording.",
               "Время примерное. Перед записью прочитайте текст с секундомером."), ""]
    for n, shot in enumerate(script["shots"], 1):
        ref = f" · {tr('Fact', 'Факт')} {shot['fact']}" if "fact" in shot else ""
        out += [f"### {n}. {shot['start']:.2f} → {shot['end']:.2f} {tr('sec', 'сек')}{ref}", "",
                f"> {md(shot['spoken'])}", "",
                f"- [ ] {md(shot['visual'])}",
                f"- {tr('On screen', 'Текст')} · {md(shot['super'])}"]
        if "asset" in shot:
            out.append(f"- {tr('Asset', 'Материал')} · {md(shot['asset'])}")
        if "emotion" in shot:
            out.append(f"- {tr('Intended feeling', 'Задуманная эмоция')} · {md(shot['emotion'])}")
        if n == script["shots"][0].get("proof_beat", -1) + 1:
            out.append("- [ ] " + tr("Check the opening promise against this take.",
                                    "Сверить обещание из начала с этим дублем."))
        out.append("")
    out += ["## " + tr("Facts to check", "Факты для сверки"), ""]
    out.extend(f"{i}. {md(v)}" for i, v in enumerate(script["facts"], 1))
    return "\n".join(out) + "\n"


def save(script, out):
    def stamp(seconds):
        return timecode(round(seconds * 100), fps=100)

    narration = "".join(f"{n}\n{stamp(s['start'])} --> {stamp(s['end'])}\n{s['spoken']}\n\n"
                        for n, s in enumerate(script["shots"], 1))
    spoken = "".join(s["spoken"] + "\n" for s in script["shots"])
    if len(spoken.encode("utf-8")) > 32768:
        raise ValueError("Keep spoken text under 32 KiB for script review.")
    files = {"spoken.txt": spoken,
             "script.json": json.dumps(script, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
             "script.md": sheet(script), "narration.srt": narration}
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, text in files.items():
        with open(out / name, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
            stream.write(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", required=True, type=Path, help="Local UTF-8 JSON, see references/screenplay.md")
    parser.add_argument("--out", required=True, type=Path, help="New shoot folder")
    parser.add_argument("--pick", type=int, choices=range(1, 6), help="Use this opening instead of the brief's pick")
    parser.add_argument("--require-arc", action="store_true",
                        help="Require five archetypes, proof beats and a change of emotion for each opening")
    args = parser.parse_args()
    try:
        data = json.loads(local_text(args.brief), object_pairs_hook=unique_object)
        script = prepare(data, args.pick, args.require_arc)
        save(script, args.out)
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps({"script": str(args.out / "script.json"), "pick": script["pick"],
                      "words": script["words"], "seconds": script["seconds"]}))


if __name__ == "__main__":
    main()
