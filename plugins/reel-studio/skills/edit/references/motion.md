# Editable motion graphics

Turn the requested copy and timing into a JSON script. Use short phrases and avoid covering faces or existing titles. For a numbered list, align each row to the corresponding spoken word by setting its `delay` in seconds from the list start. A callout points at a fixed location.

The optional renderer requires Node.js (recommended 22.12+), npm, FFmpeg and ffprobe. Run setup once. It downloads the pinned npm packages and the Remotion rendering browser to `~/.local/share/reel-studio/motion-4.0.550/`. Remotion has its [own license](https://www.remotion.dev/docs/license). Check its terms before production use.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/motion.py" setup
```

Save the following as `graphics.json`. All timestamps are in seconds on the edited timeline. `x` and `y` are canvas fractions from the top left. They locate the tip of a callout, or the start of a title or list. A list accepts up to seven rows. Adjust the script to fit the cut.

```json
{
  "accent": "#8EF4BF",
  "items": [
    {"kind":"lower-third", "at":0.2, "duration":2.5, "text":"Alex Rivera", "detail":"Photographer"},
    {"kind":"callout", "at":3, "duration":1.8, "x":0.63, "y":0.42, "text":"Focus ring"},
    {"kind":"list", "at":5, "duration":4, "rows":["Select a lens", {"text":"Set focus","delay":1}, {"text":"Check exposure","delay":2.2}]}
  ]
}
```

```sh
python3 -B "$S/motion.py" add project.json graphics.json --out edit-with-graphics
python3 -B "$S/timeline.py" render edit-with-graphics/project.json --out review-01
```

To follow subtitles, supply `--srt captions.srt` with final edit timing and replace `at` with `"cue": 1` for the first subtitle block. The cue supplies the start, default duration and fallback text. Override the latter two per item.

The new project places one silent, transparent ProRes 4444 layer above the existing tracks. The source project stays intact. The browser can move and trim that layer. Edit the script and rerun `add` on the original project in a new directory to change individual titles. The output also includes the React source `overlay.jsx`, compiled timings `props.json` and npm manifest and lockfile. To customize the animation code locally, edit the copied JSX and render it from that output directory with Remotion.

```sh
npm ci --ignore-scripts --no-audit --no-fund
./node_modules/.bin/remotion render overlay.jsx Motion custom.mov --props=props.json \
  --image-format=png --codec=prores --pixel-format=yuva444p10le --prores-profile=4444 --muted
```

Point the overlay clip's `path` to `custom.mov` in a copy of the generated project beside it. Only run JSX you trust. Inspect the final export for text fit and overlapping graphics. The overlay spans the first through last item and can extend the edit. ProRes files can be large. Split spans longer than three minutes across separate layers.

## Reuse a motion preset

Presets live in `~/.local/share/reel-studio/motion-presets/`. Use `--library DIR` before the command to select another CLI library. Each preset is one JSON file. Pick a fresh name and a fresh output directory for each revision.

In the editor, select a video, image or text clip and choose **Графика → Пресеты движения**. Save its motion or apply a saved preset to the selection. Applying is undoable. Native presets replace position, scale, rotation, opacity, keyframes and fades, including sound fades on video. Their timing stretches to the destination clip. They contain no source footage or copy.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/motion_presets.py" save push-in --project edit.json --clip clip-0
python3 -B "$S/motion_presets.py" list
python3 -B "$S/motion_presets.py" apply push-in other.json --clip title-1 \
  --text "Next steps" --color '#FFD966' --out new-title
```

Omit `--text` and `--color` to keep the target content. Use `--at` and `--duration` in seconds to override placement or length. Video must have enough source material.

To save the editable Remotion layer from the earlier example, use the directory containing `overlay.jsx` and `props.json`. This stores the source and resolved props, including subtitle text, without the movie. Review them before sharing a preset. Applying adds a new silent layer starting at zero by default and requires the optional runtime above.

```sh
python3 -B "$S/motion_presets.py" save intro --motion edit-with-graphics
python3 -B "$S/motion_presets.py" show intro
python3 -B "$S/motion_presets.py" apply intro other.json --at 2 --duration 7 \
  --set 'items.0.text=Sam Lee' --set 'items.0.detail=Editor' --set 'accent=#FFD966' \
  --set 'items.2.rows.0.text=Set exposure' --out another-intro
```

Use zero-based paths to existing string, numeric or boolean props. For bundled artwork, specify `from`, `frames` or row `delay` in the saved frame rate before scaling. The compiler adjusts these timings to the new duration and project frame rate. Very short cards or late rows may require a longer layer.

For a custom animation, put a self-contained Remotion entry in `overlay.jsx` and its data in `props.json`. Pass `--composition MyTitle` on save if its ID differs from `Motion`. Include integer `fps` and total `frames` in props. The composition must use `width`, `height`, `fps` and `frames` from props for its metadata and handle its own internal timing. Only the pinned runtime dependencies are available. Extra source files, media and fonts are not bundled. Layers are limited to three minutes.

**Custom JSX can execute code.** Only use your own trusted source. Inspect the complete source and props with `show`. After reviewing them, pass `--trust-jsx` followed by the printed SHA-256 digest on `apply`. The digest identifies the source bytes and cannot establish safety. The editor only loads native motion.
