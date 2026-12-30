# HyperFrames inserts

Use one full-frame vertical insert for one idea. Match the palette to the channel's brand guide. Start on the relevant word in the **edited** dialogue and leave time to read the last item. Use real footage when the audience needs to see a product or action. All sample numbers here are illustrative. Check every figure and unit against the source before delivery.

Run the examples from your project directory with `SKILL_DIR` set to the absolute path of the edit skill. Generating HTML takes Python, Pillow and Arial Bold or DejaVu Sans Bold. Only rendering an MP4 needs the optional local renderer.

## Preview a title or progress ring

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/hyperframes.py" create --html-only --value '72%' --label 'of the edit complete' \
  --progress 0.72 --brand 'REEL STUDIO' --accent '#77EBC6' --background '#0B1119' \
  --duration 3 --out work/metric-source
```

Open `work/metric-source/index.html` in a browser and reload to replay. The template animates escaped text and graphics locally. Use `--value` for the headline (up to 18 characters), `--label` for context (up to 48) and optional `--brand` for the channel (up to 20). For a title, omit `--progress`. For a ring, pass a fraction between 0 and 1 and check it against the literal text.

## Build a scene from JSON

Choose the example that fits the line. The five scenes tell different parts of a coffee reel. Each file works on its own.

| Editable example | When to use it | Items | Item data |
| --- | --- | --- | --- |
| [diagram](../assets/hyperframes/examples/diagram.json) | Connect the stages from bean to cup | 2–5 | Label and optional detail |
| [chart](../assets/hyperframes/examples/chart.json) | Show how much screen time each shot gets | 2–5 | Numeric `value`, optional shared `unit` |
| [comparison](../assets/hyperframes/examples/comparison.json) | Compare the rough and final cuts | 2 | Text `value` including any unit |
| [infographic](../assets/hyperframes/examples/infographic.json) | Show a recipe with different units | 2–3 | Text `value` including any unit |
| [walkthrough](../assets/hyperframes/examples/walkthrough.json) | Check off each step in a lighting setup | 2–4 | Label and optional detail |

```sh
S="$SKILL_DIR/scripts"
EXAMPLES="$SKILL_DIR/assets/hyperframes/examples"
python3 -B "$S/hyperframes.py" scene --spec "$EXAMPLES/chart.json" \
  --html-only --out work/chart-preview
```

Open `work/chart-preview/index.html`. Edit the generated `work/chart-preview/card.json` and pass that file to `scene --spec` for the next version. Keep the bundled example intact. The walkthrough animates a stylised checklist. Use a screen recording to demonstrate an actual app.

- Use a local UTF-8 JSON file up to 64 KiB. Set `type` to an example name above, give the scene a `title` (up to 48 characters), and list `items` in narration order. Each item needs a `label` (up to 26) and can include `detail` (up to 40). Use plain text. Unknown fields are rejected.
- For a chart, enter numbers from 0 to 1,000,000 with at least one positive value. If using `unit`, give every row the same unit (up to 5 characters). Use `72` and `"%"` for 72%. For comparison or infographic values use a string such as `"72%"` (up to 14 characters). Omit `value` and `unit` for diagrams and walkthroughs.
- Optional scene settings include `brand` (up to 20 characters), contrasting `accent` and `background` colors in `#RRGGBB`, `duration` (1–10 seconds, default 4), `width` (720 or 1080, default 1080) and `fps` (24, 25, 30, 50 or 60, default 30).
- For automatic timing, omit all `cue` fields. For precise timing, set a `cue` on every item in **seconds from the start of the scene**. Use increasing times on distinct frames from 0 through `duration - 0.5`. For example, with `--at 4`, the chart's second cue of `1.1` starts the bar for the pour at 5.1 seconds in a 30 fps edit.

## Install the optional local renderer

[HyperFrames](https://github.com/heygen-com/hyperframes) needs Node.js 22.19 or newer, npm, FFmpeg and ffprobe. The helper also checks installed nvm versions. Install Google Chrome locally or set `HYPERFRAMES_BROWSER_PATH` to the absolute path of a compatible Chrome executable. The wrapper requires a local browser to prevent an unexpected download.

```sh
python3 -B "$S/hyperframes.py" setup
```

Setup uses the bundled lockfile to install `hyperframes@0.10.82` into `~/.local/share/reel-studio/hyperframes-0.10.82` with npm lifecycle scripts disabled. The wrapper disables HyperFrames telemetry, update checks and optional installs. Package installation needs network access. Rendering uses the local CLI and browser. It never submits the card or project to a cloud renderer.

## Render and insert

To make a standalone clip, rerun `create` or `scene` without `--html-only` and choose a new output directory. To place the four-second chart previewed above, use an approved edit at least eight seconds long. Replace `work/coffee/project.json` with its path.

When adding a scene to the timeline, the renderer checks captions during the insert, including karaoke images. It uses `full` without active captions, `lower` when all active captions are near the top and `compact` to leave space below in other cases. A repositioned scene saves its `layout` in `card.json`. Remove that field to recalculate placement, or set it explicitly to override the default. Review the export wherever captions change position or are near the centre.

```sh
python3 -B "$S/hyperframes.py" scene --spec work/chart-preview/card.json \
  --project work/coffee/project.json --at 4 --out work/coffee-chart
python3 -B "$S/timeline.py" render work/coffee-chart/project.json --out work/coffee-final
```

- A fresh output directory receives `index.html`, `card.json` and `insert.mp4`. The wrapper runs HyperFrames lint and render, then checks dimensions, frame count, duration and a single silent H.264 stream. A local-font portability warning is expected. Confirm text layout on the rendering Mac.
- For `create`, set `--width 720` or `--width 1080` (default) for 720×1280 or 1080×1920. Choose `--duration` between 1 and 10 seconds. For `scene`, set these options in JSON. Timing rounds to whole frames. A standalone MP4 defaults to 30 fps and can be imported from the media library.
- Pair `--project` with `--at` to add a layer to a copy, `project.json`, at the project's frame rate. Keep the original media and insert folder in place. The card must fit inside the edit. It needs a free track above the picture and below active dialogue captions. Sequential cards can share an unlocked insert track if their times do not overlap.
- Review the first and last frames, caption placement, timing and audio in the export. An opaque card covers titles and graphics on lower tracks. On other aspect ratios, the portrait insert fits inside the canvas.
- To revise an insert, start from the project before that insert and choose a fresh folder. To add another, start from the latest generated project.

The helper renders only bundled templates. For custom HTML, inspect the markup, scripts and asset paths before running the [HyperFrames CLI](https://github.com/heygen-com/hyperframes#readme). Use [Remotion](motion.md) for a transparent overlay or a [Pillow insert](animation.md) for a simple title or ring without a browser renderer.
