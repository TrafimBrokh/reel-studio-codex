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

## Follow the active speaker

For a host on the primary camera and a guest on the first additional camera, estimate two voices from the primary audio and SRT, or use checked turns from [speaker captions](speakers.md).

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/multicam.py" host.mov host.srt --angle guest.mov guest.srt \
  --auto-speakers 2 -o edit/automatic.json
python3 -B "$S/multicam.py" host.mov host.srt --angle guest.mov guest.srt \
  --speakers draft/speakers.json --speaker-angle 1 0 --speaker-angle 2 1 \
  --min-shot 0.6 --hold-gap 0.4 -o edit/checked.json
```

By default speaker 1 uses the primary camera (angle 0), speaker 2 uses angle 1 and so on. With explicit assignments, only the listed speakers get their assigned angles. A JSON array of chronological turns also works, for example `[{"start":1.2,"end":3.4,"speaker":"guest"}]` with `--speaker-angle guest 1`. Use primary seconds and resolve overlaps first.

Short gaps hold the previous view for up to 0.4 seconds. Longer pauses and unmapped voices use `--fallback-angle` (default 0, or choose a wide camera). The editor combines nearby words and avoids switching to shots shorter than 0.6 seconds where footage allows. The primary video covers missing footage and its sound runs continuously. Check `speakerSwitch` in the output for the angle assignments and number of overlays. Zero overlays leaves just the primary recording.

Automatic labels are anonymous estimates numbered in order of first detected voice. Check who spoke first and review cuts with similar voices, noise or several voices in one cue. Split those cues or supply corrected turns. Choose one switching mode per run.
