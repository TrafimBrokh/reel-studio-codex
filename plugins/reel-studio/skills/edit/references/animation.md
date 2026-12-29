# Animated inserts

Use a spoken figure or short headline from the script. Pick a point where an insert clarifies the narration. Read project `brand.md` for the palette and typeface. Keep authentic footage for demonstrations.

From the project directory, set `SKILL_DIR` to the absolute directory containing `SKILL.md`. This example illustrates a stated 72% of a goal. Replace the sample data with verified figures.

```bash
python3 "$SKILL_DIR/scripts/animate.py" \
  --value '72%' --label 'of daily goal' --progress 0.72 \
  --duration 2 --accent '#77EBC6' --background '#0B1119' \
  --out marketing/animations/example/goal.mp4
```

- Omit `--progress` for a title, count or amount without a known denominator. The ring accepts a fraction from 0 to 1. Check that the value and ring agree.
- Use short, single-line text. Pass `--font /path/to/bold.ttf` for a custom font or unsupported glyphs. Check a frame near the end for legibility.
- Requires Pillow 9.1+ and FFmpeg with libx264. Renders offline to a new opaque 1080×1920 H.264 MP4, 30 fps, 0.5–10 seconds, no audio. Choose a new output name for revisions.
- Place the clip on the relevant word in the edited timeline, under captions, retaining the voice track. Record its timing and render command in `build.md`.
