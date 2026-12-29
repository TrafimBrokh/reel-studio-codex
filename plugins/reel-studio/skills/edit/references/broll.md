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
