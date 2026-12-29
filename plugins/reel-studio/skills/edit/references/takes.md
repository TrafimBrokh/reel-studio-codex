# Select takes and build a dialogue cut

Use a spoken recording with retakes and its original SRT. Generate local transcripts with [transcribe.py](edit.md) if needed. Keep each recording paired with its own timestamps.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/takes.py" primary.mov primary.srt \
  --alternate second.mp4 second.srt --visual auto --captions -o edit/selected.json
python3 -B "$S/studio.py" edit/selected.json --open
```

- The primary recording defines the script order. Adjacent repeated or closely matching lines within 25 seconds are candidates for the same line. Optional additional recordings supply alternatives in script order. Unmatched lines in additional recordings are excluded.
- Sentence punctuation and pauses of at least `--gap 0.55` seconds separate lines. For one line per cue use `--cue-lines`. Set `--threshold 1` for exact matches after normalizing case, punctuation and common fillers. Shorten `--window` to protect deliberate repeats.
- The tool scores alternatives using audio level, quiet intervals, clipping, filler words and completeness. It retains up to `--pad 0.12` seconds on either side. Gaps without transcript coverage beyond this padding are cut, including silent demonstrations. Omit `--captions` for a clean picture.

## Picture and delivery

The default `--visual auto` samples about four frames per second, up to 12 per candidate, over the spoken line without padding. Only lines with alternatives are sampled. FFmpeg and Pillow measure sharpness, exposure and changes in brightness across the picture. On macOS with Swift tools, Apple Vision also estimates head direction and movement for a single prominent face. Processing stays local.

Use `--visual frames` to skip face analysis for interviews in profile or for demonstrations. Use `--visual off` for the original audio and transcript ranking.

In the project JSON, inspect `takeReview[].candidates[]` for relative paths, times, scores and choices. Higher scores win. The `visual.penalty` is already deducted from each candidate's score and can cost at most 12.5 points.

| `visual.status` | What affected the choice |
| --- | --- |
| `pose` | Picture plus the fraction of detected poses within 20° of straight ahead in yaw and available pitch. Each candidate needs at least two pose samples and coverage of at least half its frames. Head movement counts only when each take has consecutive detections. |
| `frames` | Soft edges, very dark or washed-out images and large frame changes reduce the score. Includes fallback when Vision is unavailable or the poses are insufficient. |
| `incomplete` | A picture sample failed. All candidates in this group use audio and transcript scores alone. |

Head orientation cannot establish eye contact. Deliberate gestures, camera moves, stylized lighting and cuts can affect the measurements. Keep the original JSON for review and check rejected lines for changes in meaning, names, intentional repeats, delivery, breaths and lip sync before publishing.
