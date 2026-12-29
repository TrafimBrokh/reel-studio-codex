# Direct a cut from a brief

Use a Russian or English prompt and local media to build an editable [v2 project](timeline.md). Start with an unused project filename and export folder.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/director.py" --offline "arrival.mov" "view.png" "bed.wav" \
  --prompt '8 seconds, 9:16, cut every 2s, order 2,1. Warm, zoom, fade, music 15%, title "At last", CTA "See you soon"' \
  -o edits/trip.json
python3 -B "$S/timeline.py" check edits/trip.json
python3 -B "$S/timeline.py" render edits/trip.json --out edits/trip-export
```

```sh
python3 -B "$S/director.py" --offline "первая сцена.mov" "финал.mp4" \
  --prompt 'Сделай квадратный ролик на 6 секунд, по 1 секунде, без звука, заголовок «Утро», субтитры «Рассвет|Город просыпается», финал «До завтра»' \
  -o edits/morning.json
```

## Offline vocabulary

| Intent | Example phrases |
| --- | --- |
| Aspect and cadence | `16:9`, `4:5`, `1:1`, `25 fps`, `fast`, `по 2 секунды` |
| Selection | `order 3,1`, `reverse order`, `последние 5 секунд`, `0.5x speed`, `loop` |
| Picture | `no crop`, `ч/б`, `cool`, `vivid`, `blur`, `zoom`, `fade` for both edges, `fade in` or `плавное появление` for the opening, `fade out` or `плавное затухание` for the ending |
| Audio | `source 80%`, `mute original`, `музыка 20%`, `без музыки`, `mute` |
| Text | `title "Intro"`, `CTA "Close"`, `captions "First line\|Next line"`, `без субтитров` |

The default is a center crop at 1080×1920 and 30 fps. Number visual inputs from one, skipping audio and SRT. With no requested length each visual plays once, up to 60 seconds total. Stills default to three seconds. Specifying a cut interval takes one shot per visual unless you also set a runtime. A timed montage alternates sources and spaces repeated cuts across available footage. Without cadence, it divides time evenly and redistributes unused frames. A short video needs explicit `loop` to repeat. Stills can extend to fill the cut. Fades affect the opening and closing edges.

Separate audio plays sequentially at 25% gain until it runs out or the edit ends. Supply your own audio. Quoted captions divide the edit into equal intervals and override an optional UTF-8 SRT (1 MiB maximum) timed to the **finished edit**. No transcription or scene analysis runs. Unrecognized phrases may be ignored. Check the framing, wording and sound before delivery.

## Optional local model

The default parser runs offline. For freer wording, use an already installed local Ollama model with [structured outputs](https://docs.ollama.com/capabilities/structured-outputs). Run Ollama in [local-only mode](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features) with `OLLAMA_NO_CLOUD=1` on the **server**. Set `REEL_DIRECTOR_MODEL` to its local model name and omit `--offline`. The director sends the prompt verbatim, visual indices, kinds, durations, audio count and SRT presence to [the chat endpoint](https://docs.ollama.com/api/chat) at `127.0.0.1:11434`. It never attaches files or their paths. Keep private details out of the brief. Invalid fields, unavailable models and redirects fail the request. Review generated choices before rendering.

Python callers can use `director.plan(prompt, media, model="")` for offline operation, or omit `model` to honor the environment. The result uses absolute input paths. The CLI writes paths relative to the project file. Limits are 8,000 prompt characters, 1–200 files including at least one visual, 1,800 seconds and 512 clips including text.
