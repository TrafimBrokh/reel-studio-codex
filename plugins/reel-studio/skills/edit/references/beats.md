# Cut clips to a supplied audio track

Use an authorized local audio file and local video or image files. Run from the footage directory with a fresh project filename. The command keeps one continuous soundtrack, mutes shot audio and places editable cuts on the nearest frame.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/beats.py" bed.wav wide.mov close.mp4 portrait.jpg \
  --start 3 --duration 15 --stride 2 --pace 8:1 --out edit/pulse.json
python3 -B "$S/studio.py" edit/pulse.json --open
```

This example starts three seconds into the audio. It cuts on every second accent, then every accent starting eight seconds into the edit. The count starts on the first detected accent and resets at each `--pace SECONDS:STRIDE` change. Very short shots at the ends are avoided. Use `--fit contain` to preserve the entire image or the default center crop for a full canvas. Change the default vertical canvas with `--size 1920x1080`.

To pick windows from a [scene index](scenes.md), use a directory or its index.json file. Omit the query for all scenes.

```sh
python3 -B "$S/beats.py" bed.wav --index shots --query "lake" \
  --duration 12 --stride 2 --reuse -o edit/lake.json
```

The planner rotates through inputs and advances each video window's source offset. Stills can recur. By default a video window cannot repeat. Use `--reuse` to allow a restart once no remaining window fits. If no single shot is long enough, provide more footage or decrease the stride.

The detector measures bass and higher-frequency attacks, favors repeated pulses and adapts to changing tempo. Increase `--strength` (0–1, default 0.30) to skip weak accents or `--min-gap` (seconds, default 0.28) to skip rapid subdivisions. A clear pulse works best. Syncopation, talking, ambient music and quiet passages can produce missed or extra beats. Check the original project's `beatSync.pulses` in seconds and `cutFrames` in frames against playback. These are a record of the first cut and do not follow later manual changes. Analyze up to 30 minutes at a time.
