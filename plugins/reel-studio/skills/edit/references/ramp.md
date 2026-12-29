# Continuous speed ramps and freeze frames

Use a fresh output filename. The first example accelerates to 8× and freezes the picture for half a second at source second 1. The second fits two seconds of footage to a three-second result, including one second of freeze time.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/ramp.py" "hero shot.mov" --curve '0:1,1:8:0.5,2:0.5,3:1' -o edit/ramp.mp4
python3 -B "$S/ramp.py" "hero shot.mov" --offset 1 --length 2 --curve '0:1,1:1:1' --duration 3 -o edit/hold.mp4
python3 -B "$S/project.py" edit/ramp.mp4 -o edit/project.json
```

Each key uses `seconds:speed[:hold]`. Seconds count from the selected source in point. Start at zero and use up to 64 increasing times inside the selected interval, including its endpoint. Speed varies linearly between keys within 0.25–20× and stays constant after the last key. A hold adds up to 3600 seconds of still picture and silence. A hold at the endpoint uses the final frame.

- Moving time is the integral of inverse speed. Optional `--duration` scales all speeds equally while keeping holds fixed. An impossible fit fails. The output ends on the nearest frame, with a minimum of one frame. The command prints the actual duration and fitted keys as JSON. The source interval and output each have a 24-hour limit.
- Fast intervals skip source frames and slow ones can repeat frames. For smoother slow motion use high-frame-rate footage or try `--interpolate` for FFmpeg motion estimation. This can be slow and can distort fast motion or cuts. Inspect the result.
- By default the first audio stream follows the same curve using overlapping waveform segments at 48 kHz stereo to preserve pitch. Check sync and transients, especially at extreme speeds where short sounds can disappear. Use `--mute` for silent B-roll.
- Choose `--fps` to match the target project, default 30. Output is an opaque SDR H.264 MP4 with AAC when applicable. The CLI bakes the ramp into this asset. Keep the original and the curve to revise it. Import at normal speed and time captions to the new asset.
