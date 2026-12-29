# Animate a custom mask

Save this as `mask.json`. It moves and reshapes a four-point cutout over the first two seconds.

```json
{
  "fps": 30,
  "keyframes": [
    {"t":0, "points":[[0.05,0.2],[0.45,0.2],[0.45,0.8],[0.05,0.8]]},
    {"t":2, "points":[[0.55,0.1],[0.95,0.3],[0.95,0.7],[0.55,0.9]]}
  ]
}
```

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/paths.py" "source clip.mp4" --path mask.json --out layers/window.mov
```

Use the result as a video layer above the background in a [timeline](timeline.md). Keep the JSON for revisions. Mute one layer if the original soundtrack plays twice.

- Each `t` is seconds from the beginning of the source. Times must increase. Positions interpolate linearly. The first and last shapes hold outside the keyed interval.
- Measure coordinates from the top left of the upright picture. The bottom right is `[1,1]`. Values from −4 to 5 allow points outside the frame.
- Use `[x,y]` for a corner. For a cubic Bézier point use `[x,y,inX,inY,outX,outY]` with absolute incoming and outgoing control positions. The path closes automatically. Supply the same 3–1024 points in the same order at each time. Use one contour per pass.
- The script multiplies the mask by existing alpha, preserves RGB under transparent pixels and encodes a fresh straight-alpha ProRes 4444 MOV with the first audio stream converted to AAC if present. Transparency does not redact sensitive information. Keep these layers private.
- Designed for short SDR footage up to 16 megapixels and 8192 pixels per side. The output uses a constant integer frame rate (1–120, default 30). Large files can take significant time and disk space.
