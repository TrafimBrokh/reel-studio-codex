# Color grading

Choose an ordinary SDR video and a new filename. Preview a full-size frame with the original on the left and the graded version on the right, then apply the same options to the whole clip. Import the MP4 as a new asset or point a copy of the timeline at it.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/grade.py" preview "take 1.mov" --at 1.3 --preset portrait --exposure 0.3 -o compare.png
python3 -B "$S/grade.py" apply "take 1.mov" --preset portrait --exposure 0.3 -o corrected.mp4
python3 -B "$S/grade.py" preview "take 1.mov" --settings look.json --at 2 -o proof.png
```

Reusable `look.json` example

```json
{
  "preset": "neutral",
  "temperature": 0.18,
  "tint": -0.02,
  "shadows": 0.25,
  "highlights": -0.15,
  "curve": "0/0.02 0.30/0.28 0.8/0.84 1/1",
  "saturation": 1.1
}
```

- Presets are `neutral`, `portrait`, `amber`, `dusk`, `matte` and `silver`. Settings override preset values. Individual CLI flags override JSON. Each property accepts a matching flag such as `--highlights -0.15`.
- Temperature (warm positive), tint (magenta positive), shadows and highlights use −1 to 1. Exposure uses −4 to 4 stops with approximate SDR gamma. Contrast and saturation use 0 to 2 with 1 neutral.
- Specify `curve` for master RGB and `red`, `green`, `blue` for individual channels. Use 2–64 space-separated input/output pairs in [0,1] with increasing input. The color pipeline applies balance, tone controls, curves, saturation and finally an optional local 3D LUT.
- `--lut "Film stock.cube"` resolves from the working directory. A JSON `lut` path resolves from the settings file. Use a trusted SDR LUT, up to 64 MiB.
- The output is opaque H.264 with the first audio stream re-encoded to AAC when present. Avoid HDR, log and alpha sources. Inspect bright skin and dark detail before accepting the grade.
