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
