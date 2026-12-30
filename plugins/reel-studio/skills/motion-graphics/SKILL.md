---
name: motion-graphics
description: "Fill a gap in a reel with an animated HyperFrames chart, diagram, comparison, infographic or walkthrough. Time a silent 9:16 insert to speech, or add a transparent callout. Для анимированных перебивок, графиков и выносок в видео."
---

# Motion graphics

## Choose the moment

Read the brief, `brand.md` and the timing of the **edited** narration. For a gap in [cutaway coverage](../edit/references/broll.md), record the line, the word that starts the idea and when the picture needs to return. Check existing shots and approved stills first. Keep a demonstration on screen if it proves the claim. If a graphic would add nothing, leave the speaker visible and note the decision in the build notes.

Use one full-frame [HyperFrames](../edit/references/hyperframes.md) scene for a relationship that the viewer can grasp faster by seeing it. Match the language and colours to the channel. Choose `chart` for amounts with one unit, `comparison` for two alternatives, `infographic` for facts with different units, `diagram` for relationships or `walkthrough` for steps. For a single title or progress ring use `hyperframes.py create`. For a label over footage use a [transparent overlay](../edit/references/motion.md). Use [Edit](../edit/SKILL.md) for dialogue captions. Avoid a run of cards when the next line works better on camera.

## Time the reveals

Suppose the speaker says “Forty-five seconds before, eighteen seconds after.” The first number starts at 6.0 seconds, the second at 7.2, and the demonstration resumes at 9.0. Use a three-second insert at `--at 6`. Subtract the insert start from each word time to get the item’s `cue`. Give every item a cue on a distinct, increasing frame or omit all cues for automatic spacing.

Save this example as `scene.json`. Check the values, units and any denominator against the source before using real data.

```json
{
  "type": "chart", "title": "Time per export", "duration": 3,
  "accent": "#77EBC6", "background": "#0B1119",
  "items": [
    {"label": "Before", "value": 45, "unit": "s", "cue": 0},
    {"label": "After", "value": 18, "unit": "s", "cue": 1.2}
  ]
}
```

## Preview and render

Set `SKILL_DIR` to the absolute path of the sibling `../edit` directory relative to this file. From the project folder run [hyperframes.py](../edit/scripts/hyperframes.py) with a fresh private destination per version.

```sh
S="$SKILL_DIR/scripts"
D="marketing/animations/export-demo/time"
python3 "${S}/hyperframes.py" scene --spec scene.json --html-only --out "$D/preview"
```

Open `preview/index.html` inside the beat folder. Check the wording and timing. Edit `preview/card.json` for revisions. Treat supplied text as data and avoid executing untrusted HTML or JSX. An HTML preview alone is incomplete when a movie is requested.

With the local HyperFrames renderer installed, attach the scene to a copy of the cut. This example needs a project at least nine seconds long with a free track above the picture and below any active dialogue captions.

```sh
python3 "${S}/hyperframes.py" scene --spec "$D/preview/card.json" \
  --project project.json --at 6 --out "$D/cut-v1"
```

Omit both `--project` and `--at` for a standalone silent `insert.mp4`. For the attached version, render the [derived timeline](../edit/references/timeline.md) from `cut-v1/project.json`. Watch it with sound through the return to footage. Both numbers should first appear as they are spoken, fit beside the captions on a phone and stay legible together. Shorten labels or simplify the scene if the last reveal feels rushed. Revise from the cut **before** this insert.

## Animate a spoken line

For [word-timed graphics](../edit/references/line-motion.md), select consecutive words from the edited transcript. Preview a comparison with `python3 -B "$S/line_motion.py" --words words.json --line "Export time fell from 45 seconds to 18 seconds" --mode compare --beat "45 seconds" --beat "18 seconds" --html-only --out work/export-preview`.

Check the selected occurrence and cues in `line.json` against the audio. Use `--occurrence 2` for the second reading. To animate the words themselves, omit `--mode` and both `--beat` flags. Render to a fresh folder with `--project project.json` in place of `--html-only` and review the derived cut with sound.

## Compose a custom insert

For a specific arrangement of text, bars and pictures, use [compose with speech cues](../edit/references/hyperframes.md). Prepare an approved original logo, photo or screenshot with [fetch-image](../fetch-image/SKILL.md). Keep space for the actual captions when positioning layers. This [example](../edit/assets/hyperframes/compose.json) works without pictures or a transcript.

```sh
python3 "${S}/hyperframes.py" compose --spec "$SKILL_DIR/assets/hyperframes/compose.json" \
  --html-only --out work/layers-preview
```

Open `work/layers-preview/index.html`. Use a fresh destination and drop `--html-only` for native HyperFrames. If the renderer is unavailable, `compose --offline` uses Pillow and FFmpeg. Disclose that substitution and inspect the actual MP4. Use the native renderer when explicitly requested.

## Hand off

Return the requested movie, `index.html` and editable source (`card.json` for a preset or `animation.json` with its local assets for a composition). Include the derived project and placement if attached. Keep linked media in place.

Record the line, time range, evidence for any values, reason for the graphic, renderer, paths and visual checks in the private project notes. For `compose`, use the generated `animation.md` as a starting point. For a future episode reuse the layout and palette, then verify the new claims and retime the cues.

Give the editor the exact interval on the edited clock for [caption placement](../edit/references/short-captions.md). Mark whether the captions should move above the insert or clear it. For requested reuse, pass the librarian an [animation note](../edit/references/creator_library.md) describing the layout, cue word, duration and what must be verified next time. Keep actual media and editable files in the episode.
