# Reusable brand styles

Use a saved color palette and a transparent logo across editable projects. Pick approved colors from the brand brief and check that all titles remain legible.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/brandkit.py" list
python3 -B "$S/brandkit.py" new --palette lagoon --title '#F5F5FA' --accent '#7FFFC2' \
  --caption '#FFFFFF' --background '#101121' --logo "assets/word mark.png" \
  --corner top-right --width 0.18 --opacity 0.92 -o styles/channel.json
python3 -B "$S/brandkit.py" apply edit.json styles/channel.json -o edits/styled.json
python3 -B "$S/brandkit.py" apply edit.json sandstone -o edits/alternative.json
```

All regular text takes the title color, and clips marked as captions use the caption color. Repeat `--accent-id` on the apply command for specific text clip IDs, such as `--accent-id role` on the interview layout. Background color appears through gaps or transparency. The kit preserves timing, text sizes and motion. It cannot recolor text already rendered into an image or video.

The logo stays on an editable top layer for the duration of the project. Its width and margin are canvas fractions. Tall logos are capped at 24% of the frame height. Review corner placement against faces and platform controls. The kit references the logo relative to the kit JSON. Keep both when moving it. Apply to the editable source project. Reapplying to a styled source replaces its marked overlay. Exporters that strip custom metadata may discard this marker, so check for duplicate logos if reusing an exported project.
