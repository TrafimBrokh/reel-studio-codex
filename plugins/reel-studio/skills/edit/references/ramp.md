# Continuous speed ramps

For a smooth change of speed within one shot, render a local clip and import it on the timeline. Use a fresh output filename.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/ramp.py" "hero shot.mov" --curve '0:1,1:2,2:0.5,3:1' -o edit/ramp.mp4
python3 -B "$S/project.py" edit/ramp.mp4 -o edit/project.json
```

Each key is a **source** time in seconds and a playback multiplier. Start at zero, use increasing times within the source and speeds from 0.25 to 4. In the example the first second accelerates to double speed, the next slows to half speed, then the third returns to normal. The last speed holds to the end. Use at most 64 keys. Output duration is the integral of inverse speed, rounded to the closest output frame. Read the resulting duration from the JSON printed by the command.

- The renderer remaps presentation times continuously. Fast intervals skip source frames and slow ones can repeat frames. For smoother slow motion, use high-frame-rate footage or try `--interpolate` for FFmpeg motion estimation. This can be slow and can distort fast motion or cuts. Inspect the result.
- By default the first audio stream follows the same curve using overlapping waveform segments at 48 kHz stereo to preserve pitch. Check sync and transients, especially at extreme speeds. Use `--mute` for silent B-roll.
- Choose `--fps` to match the target project, default 30. Output is an opaque SDR H.264 MP4 with AAC when applicable. The ramp is baked into this asset. Keep the original and the curve to revise it. Import at normal speed and time captions to the new asset.
