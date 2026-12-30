# From a brief to a local rough cut

Use local recordings in argument order. The default command transcribes sound with the [installed speech model](edit.md), ranks retakes, edits the dialogue, matches optional cutaways and renders a draft and checks the output. No uploads, publishing, model downloads or external assistants run.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/auto_edit.py" "first take.mov" "results.mp4" \
  --brief '30 seconds, topic "coffee", exclude "sponsor", 9:16, title "Morning", end with "pouring"' \
  --broll "coffee beans.mp4" --broll "pouring.mov" --out "morning cut"
python3 -B "$S/studio.py" "morning cut/project.json" --open
```

For a draft without rendering, supply original UTF-8 SRT files in the same order as the primary recordings. Omit trailing SRTs or pass `--srt -` to transcribe that recording locally. Use `--language ru` or `--language en` to specify the recognizer language.

```sh
python3 -B "$S/auto_edit.py" "первый.mp4" "второй.mp4" \
  --srt "первый.srt" --srt "второй.srt" --broll "чашка.mp4" \
  --brief '25 секунд, тема «кофе», исключи «реклама», 25 fps, заверши кадром «чашка»' \
  --no-render --out "черновик"
```

- Quote the topic, excluded phrases and closing action as shown or use `--topic`, repeated `--exclude` and `--end-with`. Matching uses word overlap and visual labels. Unrecognized prose can be ignored. Verify translations, negations, names, figures and any deliberate repeats.
- [Take scoring](takes.md) compares nearby retakes within each recording using sound, text and sampled frames. [Highlight selection](highlights.md) retains complete passages in source order. The runtime is a ceiling in speech mode, default 60 seconds. A missing topic or an impossible duration stops selection. Original captions follow cuts unless the brief says `no captions`. The [director](director.md) controls aspect, fps, order, fit, color, zoom, fade, source volume, title and CTA. Speech plays at normal speed.
- Silent videos and repeated `--broll` inputs supply muted inserts. A closing shot overlays up to two seconds of the ending while preserving the original dialogue. [Visual search](scenes.md) samples shots and can miss actions. `--basic` skips Vision and CLIP. A filename match is a fallback candidate. An unmatched request leaves the original ending and a warning.
- With no detected speech, or with `--no-speech`, the offline director uses the primary footage. If Whisper is unavailable, supply SRT or explicitly choose this mode. Stills work in director mode only. Supply up to 16 primary visuals and 16 distinct video cutaways. Keep the edit at or below 512 clips including captions.
- Choose a fresh directory. Inspect `project.json`, `captions.srt` when enabled, private `review.json` with takes, cuts and matches, and [`brief.json`](brief_report.md) with requirement checks. An exact-duration check can flag a shorter dialogue cut. Keep media in place. Rendering uses macOS, Swift, Pillow and FFmpeg. Use `--size 720x1280` for a smaller canvas and export. Review `export/export.mp4`, `check/review.json` and sampled frames before sharing.

## Word-timed talking head

Use this preset when the person speaking should lead the edit. Supply source word times in seconds. A native JSON file is a list of objects such as `{"text":"coffee","start":4.23,"end":4.62}`. WhisperX exports with `word_segments` or `segments[].words` and timed `word` entries also work. **Every token needs times**. A segment transcript alone cannot anchor the cutaways.

```sh
python3 -B "$S/auto_edit.py" interview.mov --brief '45 seconds, vertical, 30 fps' \
  --talking-head --words interview.words.json \
  --broll coffee.mov --broll kettle.mov --out first-pass --no-render
python3 -B "$S/timeline.py" check first-pass/project.json
```

- With words alone the editor builds temporary SRT cues offline. Supply a matching `--srt` as well to retain your own cue groups. With neither file, the installed local recognizer produces both in one run. Repeat each option in primary file order. Use `-` placeholders to skip a source. Every supplied SRT needs its matching word file. A text or timing mismatch stops assembly.
- Selection still ranks nearby retakes and complete passages before tightening. The time limit is a ceiling. For retained passages the editor trims measured quiet of at least 0.35 seconds between protected words, keeping roughly 0.1 seconds on each side. Review quiet speech missing from the transcript and any dramatic pauses.
- Add `--trim-fillers` only when removing short isolated hesitations is appropriate. The editor looks for a small English and Russian list such as *um*, *uh* and *эм*, lasting 0.08–0.65 seconds with at least 0.2 seconds free of adjacent timed words on both sides. Listen at every join. Retake ranking and exclusion of filler-only sentences can still discard a hesitation without this flag.
- [Word-locked cutaways](broll.md#word-locked-inserts) use the edited word times. Try `--intimate` for more speaker time or `--rapid-opening` for shorter early inserts. A requested closing shot, muted source or `--no-speech` conflicts with this preset. Check the speaker and text positions in the rendered opening.
- Inspect `review.json` for `retakes`, `cuts`, source-time `trims`, and `broll` decisions. The new `words.json` uses **edited seconds** even with captions disabled. Pass it to subsequent caption tools without `--source`. Keep both reports private. After changing the timeline, remap or regenerate the timings.

For a separate take-selection pass, use `python3 -B "$S/takes.py" interview.mov interview.srt --tight --words interview.words.json --captions -o selected.json`. This command takes native word JSON. Without it, whole SRT cues are protected. Adjust `--min-silence` or `--pad`, and supply one `--alternate-words` per alternate when adding alternate timings. Check `takeSilence` and each `takeReview[].silenceCuts` before using the draft.
