# Animate an exact spoken line

Use [line_motion.py](../scripts/line_motion.py) when a creator selects a sentence from the cut and wants the words, quantities or steps to appear as they are spoken. The result is a silent, full-frame 9:16 insert. Keep a real demonstration visible if a graphic would hide the evidence. For a custom layout with photos, use [HyperFrames layers](hyperframes.md).

## Select the words

Use Python 3, Pillow and an installed Arial Bold or DejaVu Sans Bold font, including for HTML previews. Install FFmpeg with ffprobe for video output. Check mixed-direction text against the source, especially where numbers or punctuation change reading order.

Start with the checked transcript of the **edited** audio, such as `draft/words.json` from [the dialogue edit](auto_edit.md). Supply a local UTF-8 JSON file up to 8 MiB. Use a top-level list, a `words` array or `segments` containing word lists. Each word needs `word` or `text`, plus `start` and `end` in seconds in chronological order. Original recording times will drift after cuts. Save this illustrative excerpt as `words.json` to try the commands.

```json
{"words": [
  {"word":"Export",  "start":2.0, "end":2.2},
  {"word":"time",    "start":2.2, "end":2.4},
  {"word":"fell",    "start":2.4, "end":2.6},
  {"word":"from",    "start":2.6, "end":2.8},
  {"word":"45",      "start":2.8, "end":3.2},
  {"word":"seconds", "start":3.2, "end":3.7},
  {"word":"to",      "start":3.7, "end":4.0},
  {"word":"18",      "start":4.0, "end":4.4},
  {"word":"seconds.","start":4.4, "end":5.0},
  {"word":"Completion", "start":5.5, "end":5.9},
  {"word":"rose",       "start":5.9, "end":6.2},
  {"word":"from",       "start":6.2, "end":6.4},
  {"word":"20%",        "start":6.4, "end":7.0},
  {"word":"to",         "start":7.0, "end":7.2},
  {"word":"75%.",       "start":7.2, "end":8.0},
  {"word":"Record,",  "start":8.5, "end":9.0},
  {"word":"edit,",    "start":9.2, "end":9.7},
  {"word":"publish.", "start":10.0, "end":10.8}
]}
```

Set `SKILL_DIR` to the absolute path of the edit skill. Run from the project directory and use a fresh output folder per attempt. Start with a preview of the comparison.

```sh
S="$SKILL_DIR/scripts"
LINE='Export time fell from 45 seconds to 18 seconds'
python3 -B "$S/line_motion.py" --words words.json --line "$LINE" \
  --mode compare --beat '45 seconds' --beat '18 seconds' \
  --html-only --out work/export-preview
```

Open `work/export-preview/index.html`. Check `line.json` against the transcript. This selection starts at 2.0 seconds and lasts 3.0 seconds. The two beats start at 2.8 and 4.0 on the timeline, so their **local** cues are 0.8 and 2.0 seconds. The second bar should reach 40% of the first bar’s length. Verify the scale, words and units against the underlying source.

## Choose what to reveal

| Mode | What to select |
| --- | --- |
| `phrase` (default) | Reveal up to 16 transcript entries at their own cues across automatically balanced lines. Omit `--beat`. |
| `compare` | Give two nonnegative numbers, at least one positive. Use either two bare values or the same supported unit on both, such as `seconds`. |
| `progress` | Give two explicit percentages from 0% to 100%. Check that the two markers use a common 0–100% scale and denominator. |
| `steps` | Give two to four short actions from the line, in spoken order. |

```sh
python3 -B "$S/line_motion.py" --words words.json --line "$LINE" \
  --html-only --out work/export-phrase
python3 -B "$S/line_motion.py" --words words.json --line 'Completion rose from 20% to 75%' \
  --mode progress --beat '20%' --beat '75%' --html-only --out work/completion
python3 -B "$S/line_motion.py" --words words.json --line 'Record edit publish' \
  --mode steps --beat 'Record' --beat 'edit' --beat 'publish' \
  --html-only --out work/steps
```

- Select consecutive, complete timed entries up to 300 characters in total. Capitalisation and surrounding punctuation can differ. For a repeated line, inspect both timestamps and add `--occurrence 2` for its second use. If the match fails, check the actual transcript, including numeric spelling.
- Each `--beat` must occur once within the selection. Keep beats within 36 characters, in order, without overlap and starting on different frames. Choose a shorter complete thought if the insert would exceed ten seconds.
- Select each whole quantity with its spoken unit. Two bare numbers cannot reveal an omitted unit mismatch. Numeric beats accept up to 12 digits before a decimal point or comma and up to two after it. Supported units include `s`, `min`, `kg`, `km`, `GB` and `%`. Leave out grouping separators, ranges, extra labels and conversions. If the transcript spells out the numbers, use `phrase` or a separately verified [chart](hyperframes.md).

## Render and review

A reserved Producer track named `Graphics` can receive an insert under short captions when the interval is free. An existing lock, conflicting layer or other track setting still blocks the insert. At the end of the edit, the last reveal may use a 0.50 second hold instead of 0.55 seconds if all selected speech still fits. The comparison and progress labels omit trailing punctuation. `line.json` retains the original words.

Omit `--html-only` for the [native HyperFrames renderer](hyperframes.md). A preview has no movie and cannot attach to a project. With `--offline`, Pillow and FFmpeg render the insert locally. Identify the renderer used. For right-to-left text, offline rendering needs Pillow with RAQM. Standalone renders default to 1080 × 1920 at 30 fps. This example uses a 720 × 1280 canvas and contrasting hex colours. Keep the contrast between `--accent` and `--background` at least 3:1.

```sh
python3 -B "$S/line_motion.py" --words words.json --line "$LINE" \
  --mode compare --beat '45 seconds' --beat '18 seconds' \
  --width 720 --fps 30 --background '#101925' --accent '#83FACC' \
  --offline --out work/export-insert
```

To attach the graphic, supply the matching [timeline](timeline.md). The project sets the frame rate, so omit `--fps`. The insert starts on the first selected word, rounded to the nearest frame. It lasts at least one second and extends through the selected words and at least 0.55 seconds past the final word’s start. Confirm the entire interval fits in the cut with a free track above the picture and below active dialogue captions.

```sh
python3 -B "$S/line_motion.py" --words words.json --line "$LINE" \
  --mode compare --beat '45 seconds' --beat '18 seconds' \
  --project project.json --offline --out work/export-cut
python3 -B "$S/timeline.py" check work/export-cut/project.json
python3 -B "$S/timeline.py" render work/export-cut/project.json --out work/export-film
```

Review `insert.mp4` and play the rendered cut with sound. Check that each reveal lands on its word, the original voice continues, the last value remains readable and the picture returns on time. Use the actual placement from `line.json` to review [caption clearance](short-captions.md).

Keep `line.json`, `animation.md`, editable `animation.json`, `index.html`, any `assets/` folder and linked media with the episode. For a layout-only revision, keep the relative asset paths intact, edit a copy of `animation.json` and pass it to `hyperframes.py compose --spec`. After a recut, rerun the line selection using the new word timings and the project before this insert.
