# Split captions by speaker

Use the original recording and a transcript timed to that exact recording. Choose a new directory. No external service or additional model is required.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/speakers.py" interview.mov interview.srt --speakers 2 --out draft
python3 -B "$S/studio.py" draft/project.json --open
```

For finer boundaries, replace the SRT with a word JSON array such as `[{"start":0.1,"end":0.5,"text":"Hello"}]`. Use seconds in chronological order. Each SRT cue or timed word gets one label. Split long cues before processing if they include several voices. Overlapping cues are unsupported.

Set `--speakers` to the expected number of speakers, from 1 to 8, default 2. The script groups voiced audio by pitch and short-term spectral characteristics. Very similar voices can share a label. Intonation changes, music, short words and background noise can cause false speaker changes. Overlapping speech cannot be separated. Labels are anonymous estimates, local to this recording. Words without usable voicing borrow a nearby label and carry `"inferred":true`.

Listen through the results. The output contains `speakers.json` with integer speaker numbers, combined `captions.srt`, individual files like `speaker-1.srt` and an editable 30 fps project with one colored caption track per speaker. Audio-only sources use a solid background. To correct labels, copy the JSON, edit its `speaker` values and rebuild without estimating them again.

```sh
python3 -B "$S/speakers.py" interview.mov corrected.json --use-labels --out checked
```
