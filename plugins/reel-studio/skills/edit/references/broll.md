# Insert cutaways from speech

Use a [v2 timeline](timeline.md), timed words or SRT and a local [scene index](scenes.md) made from authorized footage. For visual matching, set up [CLIP](semantic.md) once and add embeddings. Run from the media project root with fresh output directories.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/scenes.py" index "kitchen.mov" "coffee shop.mp4" --out shots
python3 -B "$S/semantic.py" index shots --out library
python3 -B "$S/broll.py" project.json captions.srt library --seconds 2 --gap 2 --limit 8 --out "rough cut"
python3 -B "$S/timeline.py" check "rough cut/project.json"
```

By default, times are in the edited timeline. Use `--source` to map original times through audible clips, cuts, offsets and constant speeds. Prefer [timed words](karaoke.md) when a cut splits a sentence. An SRT cue kept in part retains its full text. For complex edits use a transcript of the edit.

```sh
python3 -B "$S/broll.py" project.json words.json shots --source "interview.mov" --mode keywords --out alternative
```

- Each SRT cue or group of up to seven words supplies one query. Auto mode uses a local CLIP index when available. It falls back to keyword search for a plain index or missing runtime or weights. No models are downloaded. Force `--mode clip` to require CLIP. English descriptions usually work best. Raise `--clip-min` from 0.24 to reject more weak matches. Scores indicate rank, not confidence.
- Keyword mode matches terms in labels, shot descriptions, OCR and speech, with common English and Russian aliases for visual subjects. An index with only thumbnails needs embeddings or descriptive labels.
- Inserts begin on the phrase start frame and use up to two seconds around the sampled frame. The default gap after each insert is two seconds, with at most eight inserts. The planner skips very short slots, reused source intervals and existing video on or above the chosen track.
- The copy keeps the original audio, length and media links. Cutaways are muted and center-cropped on `--track 1` by default. Choose a visible track above the main picture and below graphics. Existing titles and graphics on the same track stay in front.
- Review `matches.json` for selected scene IDs, scores, timing and skipped cues. A run can produce zero inserts. Keep the report private because it contains speech. Inspect the moving shots, framing, caption visibility and speech sync in `project.json` before rendering. Keep the original media in place.

## Word-locked inserts

Apply this option to a dialogue project with real word timestamps. The index needs local video scenes. No embeddings are required.

```sh
python3 -B "$S/broll.py" first-pass/project.json first-pass/words.json shots \
  --talking-head --out illustrated
python3 -B "$S/timeline.py" check illustrated/project.json
```

For source times add `--source interview.mov`. The mapper follows audible clips, offsets and playback speed. An [automatic talking-head pass](auto_edit.md#word-timed-talking-head) already writes edited times, so omit `--source` with that file. Native timed words and WhisperX word-level JSON are supported. SRT, `--mode clip` and custom generic pacing settings are incompatible with this preset.

- A literal word or contiguous phrase in the visual labels, actions, description or filename anchors the first frame. The planner favors visual evidence over filename hints. It does not infer a subject from spoken audio in the candidate video. Verify ambiguous labels and translated or inflected terms yourself.
- The first three seconds and final second stay clear of new inserts. Regular inserts last 0.5–1.5 seconds, separated by at least one second. `--rapid-opening` allows closer cuts of up to about 0.8 seconds between seconds 3 and 7. The source picture should already show the speaker. Existing overlays stay in place.
- The planner considers the whole edit before revisiting busy windows. Existing picture on or above the target layer counts toward the 50% coverage budget, reduced to 25% with `--intimate`. Each video file can appear only once among new inserts. Files already on the timeline are ineligible, including linked aliases. Separate copies of the same pixels may still repeat.
- Check `matches.json` for the spoken `wordAt`, snapped `at`, evidence and skip reasons. `coverage.insertFraction` counts newly placed inserts only. `coverage.longGaps` lists stretches longer than eight seconds without an insert or existing picture overlay. These are timeline estimates. Watch for visual contradictions, hidden faces and distracting jumps before approving the edit.
