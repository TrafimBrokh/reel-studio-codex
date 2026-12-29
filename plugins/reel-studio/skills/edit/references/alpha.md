# Adjust alpha edges

Start with a straight-alpha video from [a custom path](paths.md), [foreground removal](matte.md) or another local tool. Run on the original layer for each revision to limit re-encoding.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/alpha.py" "layers/window.mov" --expand -2 --feather 3 --opacity 0.9 --out layers/soft.mov
```

The optional `--invert` swaps transparent and opaque areas first. This exposes hidden RGB. Use a source that actually contains the background pixels. The script cannot reconstruct discarded colors. Then `--expand` shifts the outline by −512 to 512 pixels using a square minimum or maximum filter. Negative values shrink the visible region. `--feather` applies Gaussian softness in pixels from 0 to 512. Finally `--opacity` multiplies all alpha values by 0 to 1.

For animated controls, save this array in `edges.json` and add `--keys edges.json`.

```json
[
  {"t":0,"opacity":0,"expand":-12,"feather":16},
  {"t":0.4,"opacity":1,"expand":0,"feather":2},
  {"t":1.8,"feather":5}
]
```

Key times increase strictly in source seconds. Each property interpolates independently from its command-line value at time 0 and holds its final value. Expansion rounds to whole pixels. Inversion applies to the whole clip.

Use the output MOV as a [timeline](timeline.md) layer. Output is ProRes 4444 with optional AAC at 30 fps by default. Change the frame rate with `--fps` (integer, 1–120). Use short SDR clips up to 16 megapixels and 8192 pixels per side. Opaque-only source formats are rejected. Inspect edges against both dark and light footage. Transparency does not redact the source.
