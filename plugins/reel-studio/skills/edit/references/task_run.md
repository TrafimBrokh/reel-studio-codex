# Local project checks and exports

Use a fresh output directory for each command. The source project stays unchanged.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/task_run.py" analysis "project.json" --out "checks"
python3 -B "$S/task_run.py" captions "project.json" --out "text delivery"
python3 -B "$S/task_run.py" render "project.json" --out "video delivery"
```

- `report.json` lists duration, clip counts by type, and frame intervals without a visible video or image clip. Each interval includes its start and excludes its end. These structural checks ignore title coverage, fades, masks and motion within clips. An intentional background can appear in the gaps.
- Caption checks flag overlapping cues and reading speeds over 20 characters per second as suggestions for review. `captions.srt` uses existing text clips marked `caption: true`, skips hidden tracks and preserves cue timing including overlaps. It requires at least one caption. This command does no speech recognition.
- `export.mp4` uses the full timeline renderer and its standard macOS dependencies.
