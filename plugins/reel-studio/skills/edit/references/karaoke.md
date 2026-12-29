# Word-by-word highlighting

Run from the media project root with an existing [timeline](timeline.md). Set up [offline speech recognition](edit.md) once, or supply your own word timings.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/transcribe.py" interview.mov --words words.json --srt raw.srt
python3 -B "$S/karaoke.py" project.json words.json --source interview.mov --group 4 --highlight '#7BFFCC' --out highlighted
python3 -B "$S/timeline.py" render highlighted/project.json --out export-01
```

- Input JSON is an ordered array such as `[{"start":0.1,"end":0.5,"text":"Hello"},{"start":0.5,"end":1.0,"text":"there!"}]`. Optional `speaker` changes start a new phrase. Verify recognition and speaker changes against the recording.
- Use `--source` for original recording times. The tool maps audible uses of that file through cuts, offsets and constant clip speeds. Words crossing cuts are clipped to retained spans. For complex edits, simultaneous voices or variable speeds, transcribe a clean render of the edit, then omit `--source` to use output seconds.
- Use `--group 1` for single words. Otherwise the active word stays lit until the next starts within the same phrase. A pause of half a second ends a phrase. Tokens beginning on the same frame are combined. For other scripts use `--font` with a suitable local .ttf file.
- The new folder contains an editable project with transparent PNG clips, output-timed `words.json`, `style.json` and phrase-level `captions.srt`. Keep the `plates` folder. Use the SRT from this folder for delivery. To correct words, edit `words.json` and rerun on `highlighted/project.json` with `--replace-captions` and a fresh output directory. Omit `--source` for that pass. The flag removes existing caption and karaoke clips in the copy.
- Reuse the saved settings with `--style highlighted/style.json`. The settings include text color, highlight, stroke, group size, uppercase, position `y` and `size` as a fraction of the shorter canvas dimension.

## Editing phrase boundaries and accents

Add `"breakBefore": true` to a timed word to start a new phrase. Use `"accent": true` for one occurrence of a keyword. To let the highlight end at each word’s own stop time, use `--no-hold`. The phrase stays visible in the base text colour during short gaps. The default `--hold` retains continuous highlighting.

```sh
S="$SKILL_DIR/scripts"
printf '%s\n' '[{"start":0,"end":0.3,"text":"Look","accent":true},{"start":0.4,"end":0.8,"text":"closely"},{"start":0.8,"end":1.1,"text":"Here","breakBefore":true}]' > example-words.json
python3 -B "$S/karaoke.py" project.json example-words.json --no-hold --out word-edit
```

Project copies now embed the output timestamps and settings in `karaokeEdit` alongside the original sidecars. This includes the text of the transcript. Frame boundaries round to the nearest project frame, with ties rounded up. Words starting on the same frame still share a highlight.
