# HyperFrames inserts

Use one full-frame vertical insert for one idea. Match the palette to the channel's brand guide. Start on the relevant word in the **edited** dialogue and leave time to read the last item. Use real footage when the audience needs to see a product or action. All sample numbers here are illustrative. Check every figure and unit against the source before delivery.

Run the examples from your project directory with `SKILL_DIR` set to the absolute path of the edit skill. Generating HTML takes Python, Pillow and Arial Bold or DejaVu Sans Bold. Native MP4 rendering also needs the optional local HyperFrames runtime. Choose a fresh private output directory for each run.

Use `create` for a short title or ring, `scene` for a preset with ordered reveals, and [`compose`](#compose-layers-on-the-spoken-words) for custom text, images and bars timed by hand or to a word transcript.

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

## Compose layers on the spoken words

Try the [coffee ratio example](../assets/hyperframes/compose.json) for a custom layout with manual cues. In the preview’s `index.html`, check that coffee appears first and water follows. The two bars should end in a 1 to 16 ratio.

```sh
S="$SKILL_DIR/scripts"
SPEC="$SKILL_DIR/assets/hyperframes/compose.json"
python3 -B "$S/hyperframes.py" compose --spec "$SPEC" --html-only --out work/layout-preview
```

With the [local renderer](#install-the-optional-local-renderer), render the checked layout to a standalone silent `insert.mp4`.

```sh
python3 -B "$S/hyperframes.py" compose --spec work/layout-preview/animation.json --out work/layout-native
```

Without Chrome or the HyperFrames runtime, `compose --offline` renders the same layout with Pillow, FFmpeg and ffprobe. Fonts and image sampling may differ. Identify the renderer used and check the actual movie. Use native HyperFrames when specifically requested.

```sh
python3 -B "$S/hyperframes.py" compose --spec work/layout-preview/animation.json --offline --out work/layout-offline
```

### Add an original image

Suppose the speaker explains when to pour and how slowly. Use an approved still showing the pour if it helps the viewer. For this example supply your own `pour.jpg`. Record the actual origin, rights and credit with [fetch-image](../../fetch-image/SKILL.md). Keep `kit/manifest.json` and check `kit/image-01.png` before using it. For screenshots, crop away private data first. Use an original logo when a brand mark is required.

```sh
python3 -B "$S/fetch-image.py" local pour.jpg --kind image --rights owned \
  --source 'Coffee demo shoot' --out kit
```

Save the following as `beat.json` beside the `kit` folder. This composition starts on the pour. Its underline appears when “slowly” is spoken.

```json
{
  "line": "Pour slowly.", "why": "Highlight the thin stream from the kettle.",
  "duration": 3, "width": 720, "background": "#0B1119",
  "layers": [
    {"kind": "image", "file": "kit/image-01.png", "box": [90, 240, 900, 760],
     "cue": 0, "motion": "cut", "credit": "Coffee demo shoot"},
    {"kind": "text", "text": "Pour slowly", "size": 100, "box": [90, 1020, 900, 155],
     "anchor": "Pour", "motion": "fade"},
    {"kind": "bar", "color": "#77EBC6", "box": [260, 1190, 560, 20],
     "anchor": "slowly", "motion": "wipe"}
  ]
}
```

Save the matching word timings from the **edited** audio as `words.json`. At 30 fps the wipe starts at frame 12, 0.4 seconds into the insert. It has zero width at that instant and becomes visible on frame 13. Frame numbers start at zero.

```json
{"words": [
  {"word": "Pour", "start": 4.0, "end": 4.3},
  {"word": "slowly.", "start": 4.4, "end": 5.0}
]}
```

```sh
python3 -B "$S/hyperframes.py" compose --spec beat.json --words words.json --at 4 \
  --html-only --out work/pour-preview
```

Read `work/pour-preview/animation.md` and check the cues in `animation.json`. To attach this insert, use a v2 cut at least seven seconds long with a free track above the picture and below any active dialogue captions. Reuse the original anchored spec so the cues snap to the project frame rate.

```sh
python3 -B "$S/hyperframes.py" compose --spec beat.json --words words.json --at 4 \
  --project work/coffee/project.json --out work/pour-cut
python3 -B "$S/timeline.py" check work/pour-cut/project.json
python3 -B "$S/timeline.py" render work/pour-cut/project.json --out work/pour-film
```

### Layout and timing rules

Use a local UTF-8 JSON spec up to 64 KiB. Avoid symbolic links and paths containing `..`.

- Supply the spoken `line` and the visual rationale `why` (up to 300 characters each), `duration` (1–10 seconds) and 1–16 `layers` in back-to-front order. Use single-line printable text. Optional settings include `background` in `#RRGGBB`, `width` of 720 or 1080 (default) and `fps` of 24, 25, 30 (default), 50 or 60.
- Every `box` is an integer `[left, top, width, height]` inside a **1080 × 1920** canvas even when exporting at 720. Text and image boxes must be at least 18 pixels on each side, bars at least one pixel. Custom boxes stay where you put them. Keep them clear of captions and platform controls.
- Use `text` for one centred line (up to 64 characters, optional `size` from 18 to 240) or `bar` for a solid rectangle. Both accept a hex `color`. A long line may shrink to fit.
- An `image` fits its box without cropping. Set `file` to a relative PNG, JPEG or still WebP path inside the spec directory tree. Limits are 32 MiB and 24 megapixels per file, 120 megapixels per batch. Keep `credit` to a public label of up to 240 characters. Exclude signed links and deliver any required attribution separately. Remote assets, SVG and executable markup are unsupported.
- Set one of `cue` (seconds from insert start) or `anchor` (word or phrase) per layer. Layers can start together. Keep the final reveal at least half a second before the end. Use `motion` of `rise` (default), `fade` or `wipe` for a 0.32-second entrance, or `cut` for immediate display. Layers hold to the end.
- Supply `--words` only for anchors. Use a UTF-8 JSON file up to 8 MiB with a top-level list, a `words` array or `segments` containing word lists. Include `word` or `text` plus `start` and `end` in seconds, sorted by start. Match consecutive words beginning within the scene, ignoring case and surrounding punctuation. Disambiguate repeats with `"occurrence": 2` for the second match in this scene. Review suspected transcription errors before editing anchors.
- `--at` is the absolute start in edited seconds. It defaults to zero for a standalone composition. Supply it explicitly when attaching to a project. To attach an offline render, add `--offline` to the composition command with `--project`. A preview cannot be attached.
- Keep `animation.json`, the prepared PNGs under `assets/`, `index.html` and the private `animation.md` together. The normalized JSON has manual cues and replays without a transcript. Keep the original anchored spec and timings separately for recuts.

## Install the optional local renderer

[HyperFrames](https://github.com/heygen-com/hyperframes) needs Node.js 22.19 or newer, npm, FFmpeg and ffprobe. The helper also checks installed nvm versions. Install Google Chrome locally or set `HYPERFRAMES_BROWSER_PATH` to the absolute path of a compatible Chrome executable. The wrapper requires a local browser to prevent an unexpected download.

```sh
python3 -B "$S/hyperframes.py" setup
```

Setup uses the bundled lockfile to install `hyperframes@0.10.82` into `~/.local/share/reel-studio/hyperframes-0.10.82` with npm lifecycle scripts disabled. The wrapper disables HyperFrames telemetry, update checks and optional installs. Package installation needs network access. Rendering uses the local CLI and browser. It never submits the card or project to a cloud renderer.

## Render and insert a preset

To make a standalone clip, rerun `create` or `scene` without `--html-only` and choose a new output directory. To place the four-second chart previewed above, use an approved edit at least eight seconds long. Replace `work/coffee/project.json` with its path.

When adding a `scene` preset to the timeline, the renderer checks captions during the insert, including karaoke images. It uses `full` without active captions, `lower` when all active captions are near the top and `compact` to leave space below in other cases. A repositioned scene saves its `layout` in `card.json`. Remove that field to recalculate placement, or set it explicitly to override the default. Review the export wherever captions change position or are near the centre.

```sh
python3 -B "$S/hyperframes.py" scene --spec work/chart-preview/card.json \
  --project work/coffee/project.json --at 4 --out work/coffee-chart
python3 -B "$S/timeline.py" check work/coffee-chart/project.json
python3 -B "$S/timeline.py" render work/coffee-chart/project.json --out work/coffee-final
```

- A fresh output directory receives `index.html`, `card.json` and `insert.mp4`. The wrapper runs HyperFrames lint and render, then checks dimensions, frame count, duration and a single silent H.264 stream. The renderer may warn about local fonts. Confirm text layout on the rendering Mac.
- For `create`, set `--width 720` or `--width 1080` (default) for 720×1280 or 1080×1920. Choose `--duration` between 1 and 10 seconds. For `scene`, set these options in JSON. Timing rounds to whole frames. A standalone MP4 defaults to 30 fps and can be imported from the media library.
- Pair `--project` with `--at` to add a layer to a copy, `project.json`, at the project's frame rate. Keep the original media and insert folder in place. The card must fit inside the edit. It needs a free track above the picture and below active dialogue captions. Sequential cards can share an unlocked insert track if their times do not overlap.
- Review the first and last frames, caption placement, timing and audio in the export. An opaque card covers titles and graphics on lower tracks. On other aspect ratios, the portrait insert fits inside the canvas.
- To revise an insert, start from the project before that insert and choose a fresh folder. To add another, start from the latest generated project.

## Review the insert in the cut

For the unmodified four-second chart above, this extracts the entry, two intermediate states and last frame from the rendered insert at 30 fps. Adjust zero-based frame numbers for a different duration or rate.

```sh
ffmpeg -v error -nostdin -n -i work/coffee-chart/insert.mp4 \
  -vf "select='eq(n,0)+eq(n,24)+eq(n,60)+eq(n,119)',scale=270:-2,tile=4x1" \
  -frames:v 1 work/coffee-chart/check.png
```

Inspect the frames at phone size. For the coffee chart, the first sip should appear before the pour, then the recipe. Check the typeface, contrast, figure labels and any image credits. Play `work/coffee-final/export.mp4` through the transitions with sound. Confirm the full-screen layer leaves captions readable, speech uninterrupted and the next demonstration visible on time. If the new timing obscures a step, shorten the graphic or leave that shot visible. Record the outcome with the project notes.

For a transparent overlay use [Remotion](motion.md). A [Pillow insert](animation.md) can render a title or ring without a browser. Keep untrusted HTML, JSX and executable scripts out of these workflows.
