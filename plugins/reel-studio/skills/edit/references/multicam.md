# Synchronize cameras using speech

Use continuous recordings of the same event. Generate each original SRT independently with [transcribe.py](edit.md). Put the best microphone on the primary timeline.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/multicam.py" primary.mov primary.srt \
  --angle close.mp4 close.srt --angle wide.mov wide.srt \
  --every 4 -o edit/angles.json
python3 -B "$S/studio.py" edit/angles.json --open
```

The project keeps the primary recording and its sound intact. Additional angles are muted full-frame overlays in a repeating rotation. Outside their overlap the primary camera stays visible. Check any center crop. To choose switches, replace `--every 4` with e.g. `--switch 1 4.2 7 --switch 2 10 14`. Times are primary seconds. Additional cameras are numbered from 1 by argument order.

The `cameraSync` report lists overlap and estimated offsets from unique matching words and pairs. Positive offsets read later in the other camera's file. At least two distinct cues must agree, with a majority within 0.35 seconds of the median. Check lip sync at both ends. Use `--nudge 1 -0.1` to read angle 1 a tenth of a second earlier. Save a fresh project for each revision.

This is a constant offset estimate at 30 fps. Changing clock drift, edits, heavy repetition, translation and inaccurate transcripts can produce poor matches. Split discontinuous recordings into separate sections first.
