# HyperFrames inserts

Use a short, full-frame vertical card to illustrate one phrase in the approved cut. Take the colors from the channel's brand guide. Time the insert to the relevant word in the edited dialogue. Only show figures the source supports. The example below uses an illustrative value.

## Write an editable composition

This writes a self-contained HTML file and a JSON record of the inputs. No Node installation, browser or account is required to generate the HTML. The generator needs the usual Python environment with Pillow and Arial Bold or DejaVu Sans Bold.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/hyperframes.py" create --html-only --value '72%' --label 'of the edit complete' \
  --progress 0.72 --brand 'REEL STUDIO' --accent '#77EBC6' --background '#0B1119' \
  --duration 3 --out work/metric-source
```

Open `work/metric-source/index.html` in a browser to see the motion. CSS animates the text, progress arc and vector ribbons. User input is escaped as plain text. The template uses no script, CDN, hosted font or external image. For a title, omit `--progress`. The label and value remain literal, so check that percentages agree with the progress fraction.

## Install the optional local renderer

[HyperFrames](https://github.com/heygen-com/hyperframes) needs Node.js 22.19 or newer, npm, FFmpeg and ffprobe. The helper also checks installed nvm versions. Install Google Chrome locally or set `HYPERFRAMES_BROWSER_PATH` to the absolute path of a compatible Chrome executable. The wrapper requires a local browser to prevent an unexpected download.

```sh
python3 -B "$S/hyperframes.py" setup
```

Setup uses the bundled lockfile to install `hyperframes@0.10.82` into `~/.local/share/reel-studio/hyperframes-0.10.82` with npm lifecycle scripts disabled. The wrapper disables HyperFrames telemetry, update checks and optional installs. Package installation needs network access. Rendering uses the local CLI and browser. It never submits the card or project to a cloud renderer.

## Render and insert

```sh
python3 -B "$S/hyperframes.py" create --brand 'WILD NORTH' --value 'The summit' \
  --label 'A view above the clouds' --accent '#FAA553' --background '#1A1021' \
  --duration 2 --width 720 --project work/north/project.json --at 4 \
  --out work/north-card
python3 -B "$S/timeline.py" render work/north-card/project.json --out work/north-final
```

- A fresh output directory receives `index.html`, `card.json` and `insert.mp4`. The wrapper runs HyperFrames lint and render, then checks dimensions, frame count, duration and a single silent H.264 stream. A local-font portability warning is expected. Confirm text layout on the rendering Mac.
- Use `--width 720` or `--width 1080` (default) for 720×1280 or 1080×1920. Choose 1–10 seconds. Timing rounds to whole frames. With no `--project` or `--at` the insert renders at 30 fps. It can be imported from the media library like any local MP4.
- Supplying both flags adds a new layer to a copy, `project.json`, at the edited project's frame rate. The card must fit within the edit. The copy still references original media. Keep it in place. The helper requires a free track above the picture and below any active dialogue captions. Producer reserves a lane below captions on new dialogue cuts. Sequential cards may share an unlocked insert lane if their times do not overlap. The opaque card covers other titles and graphics on lower tracks. Check the first and last frame, caption placement, duration and audio after export. On other aspect ratios, the portrait insert fits inside the canvas.
- Always choose a fresh folder when revising a card. Rerun `create` with new copy or timing. It only renders the bundled template. For custom HTML, inspect all markup, scripts and asset paths yourself before running the [HyperFrames CLI](https://github.com/heygen-com/hyperframes#readme). Use [Remotion](motion.md) for a transparent overlay or a [Pillow insert](animation.md) when a browser renderer is unavailable.
