# Cut a long interview to a short highlight reel

Use one local video with sound and a [source transcript](edit.md). Supply SRT or a timed JSON array with `start`, `end` in seconds and `text`, such as the output of `transcribe.py --words`. Check for missing speech and overlapping timestamps first.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/highlights.py" "field test.mp4" "field test.srt" \
  --target 60 --topic "battery life" --opening "the result" \
  --exclude "our sponsor" --captions --review short/cuts.json -o short/project.json
python3 -B "$S/timeline.py" check short/project.json
python3 -B "$S/studio.py" short/project.json --open
```

- Omit the topic, opening and exclusion flags for automatic selection. The tool ranks recurring terms, specific details and evidence phrases, discounts repeated ideas and keeps selected passages in source order. It may keep an adjacent explanation or a question with its answer. Punctuation at cue boundaries and gaps of at least 0.8 seconds separate sentences. Use `--cue-lines` when each cue already holds a complete thought.
- `--topic` requires at least one significant query word per passage, except for an explicit opening. `--opening` moves a sentence containing the given phrase to the front. Repeat `--exclude` to skip sentences containing particular phrases. Matching ignores case and punctuation. Use actual transcript wording. At least one topic match must fit when requested.
- `--target` caps output seconds, default 60. The cut may finish early to avoid truncating speech. `--fps` defaults to 30. `--size` defaults to the full source picture. `--captions` retains editable cues on track 1.
- Review `highlightReview` in the v2 project or save it separately with `--review`. Compare each quote and source interval to the original before [rendering](timeline.md). The local ranking uses English and Russian word lists and literal text. It can miss visual moments, paraphrases, qualifications or context. Check names, meaning, cuts and lip sync manually.
