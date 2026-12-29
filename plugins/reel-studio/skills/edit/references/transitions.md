# Motion transitions

Join two local video clips with a moving transition. Pick a fresh output. The overlap uses the end of the first clip and the start of the second, so two 5-second shots with a 0.6-second transition run 9.4 seconds.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/transitions.py" "wide shot.mov" closeup.mp4 \
  --style swipe --duration 0.6 --size 1080x1920 --out renders/joined.mp4
python3 -B "$S/transitions.py" morning.mp4 evening.mp4 \
  --style light-leak --duration 0.8 --fit contain --project edits/sunset
python3 -B "$S/studio.py" edits/sunset/project.json --open
```

Choose `zoom-in` to push into the outgoing shot, `zoom-out` to pull back from the incoming shot, `swipe` for a horizontal push, `light-leak` for a warm moving exposure streak or `film-burn` for a glowing irregular reveal. The two light effects can create bright flashes. Preview the transition and check faces, text and exposure.

- The overlap is rounded to 30 fps. Use at least three frames and up to ten seconds, leaving at least one frame on each side. Trim footage first if the transition should land elsewhere.
- The first clip sets the output size unless overridden. `--fit cover` center-crops. Use `--fit contain` for black padding. Use square-pixel SDR footage and even output dimensions from 64 through 4096.
- `--out` creates one H.264 MP4. A linear audio crossfade uses both clips' first audio streams, with silence for missing tracks. Two silent inputs produce silent video. Check overlapping speech.
- `--project` creates a [v2 timeline](timeline.md) and a silent `transition.mp4` layer. The original source clips remain editable beneath it, with timed audio fades. Keep both sources and the layer. Regenerate the transition if you change the shots, timing or framing. The effect itself is baked into the layer.
