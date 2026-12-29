# Automatic portrait framing

Build a new editable project from a single continuous shot. For face detection use macOS with Apple Vision and Swift command line tools. Set `S="$SKILL_DIR/scripts"`.

```sh
python3 -B "$S/reframe.py" interview.mov --size 1080x1920 --out edit/portrait
python3 -B "$S/studio.py" edit/portrait/project.json --open
```

- The detector samples ten frames per second, starts on the largest face and follows nearby detections. In a group, set `--subject-x .75` to start near the right side. This selects by location. If no faces are detected, choose a closer shot or supply a [tracked box](track.md).
- Use `--start 5 --duration 10` to select ten seconds from the fifth second. Split at camera changes. A run can contain up to 36,000 frames at 30 fps. Use square pixels.
- The editor keeps the entire source available for panning by scaling a contained layer to fill the canvas. Position keys move the picture underneath the crop, clamped to its edges. Output is centered wherever the picture allows. For matching aspect ratios use `--zoom 1.15` to leave space to pan. Total scale is capped at 5×.
- Adjust `--smooth .35` in seconds to damp jitter. Zero disables smoothing. The first and last detected positions hold across missing head and tail samples. Gaps between detections interpolate. Inspect rapid movement, profiles, cuts and shots with several people. Change the keyframes manually if the crop drifts.
- The output includes `analysis.json` with local face boxes. Keep these coordinates private. Pass `--path edit/portrait/analysis.json` to reuse or correct the path without rerunning Vision. Use the same input, start and duration. For object framing, use `analysis.json` from `track.py` instead. Always pick a fresh output directory.
