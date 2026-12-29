# Color grading

## Editor

Select an unlocked SDR video clip and open **Инструменты → Графика → Цветокоррекция и LUT**. Pick a preset or adjust its sliders. The file picker accepts a local UTF-8 3D .cube up to 10 MiB within Studio's 16 MiB request limit. Choose a clip frame and press **Сравнить** to compare the original on the left with the new look on the right. The frame accounts for trimming and speed. Timeline effects and other layers are excluded.

**Применить** renders the full source as a separate MP4 and updates only the selected clip. Save the project normally. Reopen this tool to change the settings from the original or use **Вернуть исходник**. Keep the original media and the project's .reel-studio folder together. That folder holds the render, its JSON recipe and any applied LUT. Each application needs space for another render.

## Film grain and lens effects

The same editor panel includes **Зерно плёнки**, **Виньетка** and **Дисторсия объектива**. The frame comparison shows a single sample. Play the applied clip to see the moving grain. Try a low grain setting first and check it at full resolution. Downscaling and export compression can hide fine grain.

The effects run after the LUT. Distortion applies a radial lens warp from −0.5 to 0.5. Positive values can reveal black borders. Vignette darkens the edges from 0 to 1. Grain adds fresh luminance noise to each frame from 0 to 1. All three default to 0 and keep the original frame size.

## Command line

Choose an SDR video and a new filename. Preview a full-size frame, then apply the same options to the whole file. Import the MP4 as a new asset or point a copy of the timeline at it.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/grade.py" preview "take 1.mov" --at 1.3 --preset portrait --exposure 0.3 -o compare.png
python3 -B "$S/grade.py" apply "take 1.mov" --preset portrait --exposure 0.3 -o corrected.mp4
python3 -B "$S/grade.py" preview "take 1.mov" --settings look.json --at 2 -o proof.png
python3 -B "$S/grade.py" apply "take 1.mov" --lut "Film stock.cube" --lut-mix 0.65 -o look.mp4
python3 -B "$S/grade.py" apply "take 1.mov" --grain 0.24 --vignette 0.35 --distortion -0.08 -o print.mp4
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
- CLI LUT paths resolve from the working directory. A JSON lut path resolves from the settings file. Use a trusted 3D SDR table up to 64 MiB with LUT_3D_SIZE from 2 to 128 and exactly size³ RGB triples. Optional TITLE, DOMAIN_MIN, DOMAIN_MAX and comments are supported. Combined 1D and 3D tables are unsupported. The lut_mix setting blends the mapped RGB with the preceding corrections from 0 to 1 (default 1).
- The output is opaque H.264 with the first audio stream re-encoded to AAC when present. Avoid HDR, log and alpha sources. Inspect bright skin and dark detail before accepting the grade.
