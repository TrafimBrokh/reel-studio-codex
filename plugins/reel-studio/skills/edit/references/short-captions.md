# One-line captions for a short video

Start with a [v2 timeline](timeline.md) and checked word timings, such as a [draft](auto_edit.md) from `auto_edit.py --talking-head`. Run from the media project root with Pillow and FFmpeg. Rendering also needs macOS and Swift command line tools.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/short_captions.py" draft/project.json draft/words.json \
  --replace-captions --out subtitled
python3 -B "$S/timeline.py" check subtitled/project.json
python3 -B "$S/timeline.py" render subtitled/project.json --out export-01
```

Choose fresh output directories and leave a free track above the picture layers. Include `--replace-captions` if the draft has subtitle or karaoke clips to remove in the copy.

## Check the timing

Supply a chronological JSON array with one word per entry in **edited seconds**.

```json
[
  {"start": 0.1, "end": 0.4, "text": "Same"},
  {"start": 0.4, "end": 0.9, "text": "beans?", "accent": true}
]
```

For [source timings](karaoke.md) from `transcribe.py interview.mov --words raw.json`, pass `raw.json` and `--source interview.mov` to map the words through audible cuts. Omit `--source` for `draft/words.json` or a transcript of the finished cut. Check names, numbers and words split by edits.

The tool groups two or three words per line. Sentence endings, pauses, changes in `speaker` and `"breakBefore": true` can leave a word on its own. Words starting on the same frame share a highlight. Use `"accent": true` to override automatic emphasis in a group and `--font` for a local TTF that covers the spoken language.

## Make room for a title or a graphic

Mark existing graphics in `cards.json`. This example hides captions over a chart, then raises them above a lower graphic. The optional `y` places the caption centre 18% to 60% down the frame.

```json
[
  {"start": 3, "end": 5},
  {"start": 5, "end": 7, "y": 0.20}
]
```

Save an editorial conclusion in `payoff.json`, separate from the transcript. Set `reviewed` to `true` only after checking the claim against the recording.

```json
{"start":8,"end":10,"text":"A finer grind slowed the pour","reviewed":true}
```

```sh
python3 -B "$S/short_captions.py" draft/project.json draft/words.json \
  --replace-captions --hook "Slower pour?" --hook-duration 2 --face-top 0.30 \
  --cards cards.json --payoff payoff.json --out illustrated
python3 -B "$S/timeline.py" check illustrated/project.json
python3 -B "$S/timeline.py" render illustrated/project.json --out export-02
```

Use any combination of hook, cards and conclusion in non-overlapping intervals. Always give these times in edited seconds. If a group spans conflicting graphics, set `"breakBefore": true` on the first word of the next graphic or adjust the intervals.

Measure the highest point of the face during the opening. Here `--face-top 0.30` places the title above a face starting 30% down the frame. Check for other titles before adding one.

## Review and deliver

- Inspect each group's `display` in `short-captions.json`. Expect `caption` at the usual height, `raised` above a graphic, `card` when hidden and `payoff` when replaced by the conclusion. Even a partial overlap affects the whole group. Play through the boundaries and check face clearance, text size and the final word.
- Keep the media, `plates/`, `project.json`, `words.json` and `style.json` in place. Edit text clips `short-hook` and `short-payoff` directly. The [word editor](word-editor.md) can reflow captions. After correcting timings, rerun from the draft to preserve one-line grouping and graphic gaps.
- Pair `export-01/export.mp4` with `subtitled/captions.srt`, or `export-02/export.mp4` with `illustrated/captions.srt`. This file preserves the spoken words through every graphic and excludes editorial text. The timeline exporter cannot reconstruct the transcript from PNG overlays.
