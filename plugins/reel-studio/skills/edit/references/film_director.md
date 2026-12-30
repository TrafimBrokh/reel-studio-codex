# Read an edit like a director

Run this on the finished export. You can add the matching v2 timeline for clip numbers and a title reading-speed check. FFmpeg, ffprobe and Pillow run locally. No external model or account is required.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/film_director.py" "edit/export/export.mp4" \
  --project "edit/project.json" --out "edit/film.json"
```

Omit `--out` to print the JSON. Use a fresh filename for each cut. The report uses Russian descriptions and timings in seconds. Neither input is modified. The script accepts MP4, MOV and WebM files up to 30 minutes and 8192 pixels on each side.

## Choose a revision

1. Read `summary.hook` for the opening, `pace` for estimated shot length and `arc` for the energy progression. `peak` marks the start of the highest-energy interval. Compare that moment with your intended reveal.
2. Seek to each recommendation. A quiet opening can be deliberate. Try a second cut that introduces movement earlier. In a long spoken passage, cover a visual pause with a related cutaway while keeping the voice uninterrupted. Compare the two exports in context.
3. Review `segments` around a drop in `attention`. This 0–100 index combines contrast, changes between frames, moderate cuts and sound variation. Dense cutting can lower it. `energy` tracks intensity separately. Both are editorial cues. Only [audience measurements](retention.md) can show observed retention for the published cut.
4. For a second opinion on story and imagery, use the optional [local visual model](film_vision.md). Check every proposed change against the footage.

## Interpreting the evidence

- The director samples six 48×48 pictures per second. A potential cut requires a large change across much of the frame relative to surrounding motion. `cutTimes` are approximate. Quick flashes and camera moves can look like edits, while dissolves and similar shots can pass undetected.
- `motion` excludes detected cuts. `audioDb` measures the first audio stream using 100 ms RMS windows with a floor of −80 dBFS. A missing stream gives `null`. Loudness, variation and movement contribute to the energy estimate. `emotion` describes the scene through color, brightness, contrast and rhythm. A person's state of mind cannot be inferred from these measurements.
- `focusX` and `focusY` place the estimated center of visual detail between 0 and 1 from the top left. The estimate uses edges and color differences. A flat image can return `null`. `negativeSpace` is the fraction of a 6×6 grid with low edge density. Check for faces and important objects before placing text.
- The report uses one-second intervals, widening to two or three seconds for longer films. A short tail merges into the last interval. Up to 24 time-coded suggestions include one-based project `clipNumbers` when available. They indicate overlapping placements, including layers that may be occluded. Hidden tracks are excluded. The title check flags text of eight or more non-space characters above 20 characters per second as a reading-risk heuristic.
- Project media are never opened. If project and video durations differ by more than 0.1 seconds, `projectMatchesDuration` is false and all project hints are omitted. Equal runtime alone cannot identify the correct version.
