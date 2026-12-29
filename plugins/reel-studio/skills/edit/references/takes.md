# Select takes and build a dialogue cut

Use a spoken recording with retakes and its original SRT. Generate local transcripts with [transcribe.py](edit.md) if needed. Keep each recording paired with its own timestamps.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/takes.py" primary.mov primary.srt \
  --alternate second.mp4 second.srt --captions -o edit/selected.json
python3 -B "$S/studio.py" edit/selected.json --open
```

- The primary recording defines the script order. Adjacent repeated or closely matching lines within 25 seconds are candidates for the same line. Optional additional recordings supply alternatives in script order. Unmatched lines in additional recordings are excluded.
- Sentence punctuation and pauses of at least `--gap 0.55` seconds separate lines. For one line per cue use `--cue-lines`. Set `--threshold 1` for exact matches after normalizing case, punctuation and common fillers. Shorten `--window` to protect deliberate repeats.
- The tool scores alternatives using audio level, quiet intervals, clipping, filler words and completeness. It retains up to `--pad 0.12` seconds on either side. Gaps without transcript coverage beyond this padding are cut, including silent demonstrations. Omit `--captions` for a clean picture.
- Check every proposed deletion. The source project JSON includes `takeReview` with relative paths, candidate times, measurements and choices. Keep this file locally for audit. Review selected and rejected lines against the recordings for names, changing claims, intentional repetitions, delivery, breaths and lip sync. A relative audio score cannot assess acting, intelligibility or visual quality.
